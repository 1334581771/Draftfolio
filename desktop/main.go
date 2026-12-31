//go:build windows

package main

import (
	"archive/zip"
	"bytes"
	"crypto/sha256"
	_ "embed"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

//go:embed engine.zip
var bundle []byte

var (
	user32   = syscall.NewLazyDLL("user32.dll")
	shell32  = syscall.NewLazyDLL("shell32.dll")
	kernel32 = syscall.NewLazyDLL("kernel32.dll")

	procRegisterClassExW   = user32.NewProc("RegisterClassExW")
	procCreateWindowExW    = user32.NewProc("CreateWindowExW")
	procDefWindowProcW     = user32.NewProc("DefWindowProcW")
	procGetMessageW        = user32.NewProc("GetMessageW")
	procTranslateMessage   = user32.NewProc("TranslateMessage")
	procDispatchMessageW   = user32.NewProc("DispatchMessageW")
	procPostQuitMessage    = user32.NewProc("PostQuitMessage")
	procPostMessageW       = user32.NewProc("PostMessageW")
	procDestroyWindow      = user32.NewProc("DestroyWindow")
	procLoadIconW          = user32.NewProc("LoadIconW")
	procCreatePopupMenu    = user32.NewProc("CreatePopupMenu")
	procAppendMenuW        = user32.NewProc("AppendMenuW")
	procTrackPopupMenu     = user32.NewProc("TrackPopupMenu")
	procDestroyMenu        = user32.NewProc("DestroyMenu")
	procGetCursorPos       = user32.NewProc("GetCursorPos")
	procSetForegroundWin   = user32.NewProc("SetForegroundWindow")
	procMessageBoxW        = user32.NewProc("MessageBoxW")
	procShellNotifyIconW   = shell32.NewProc("Shell_NotifyIconW")
	procGetModuleHandleW   = kernel32.NewProc("GetModuleHandleW")
)

const (
	wmApp          = 0x8000
	wmTray         = wmApp + 1
	wmDestroy      = 0x0002
	wmClose        = 0x0010
	wmCommand      = 0x0111
	wmLButtonDbl   = 0x0203
	wmRButtonUp    = 0x0205
	wmLButtonUp    = 0x0202
	nimAdd         = 0x00000000
	nimDelete      = 0x00000002
	nifMessage     = 0x00000001
	nifIcon        = 0x00000002
	nifTip         = 0x00000004
	mfString       = 0x00000000
	mfSeparator    = 0x00000800
	tpmBottomAlign = 0x0020
	tpmLeftAlign   = 0x0000
	idiApplication = 32512

	cmdOpenWeb  = 1001
	cmdOpenDir  = 1002
	cmdQuitApp  = 1003
)

type wndClassExW struct {
	cbSize        uint32
	style         uint32
	lpfnWndProc   uintptr
	cbClsExtra    int32
	cbWndExtra    int32
	hInstance     uintptr
	hIcon         uintptr
	hCursor       uintptr
	hbrBackground uintptr
	lpszMenuName  *uint16
	lpszClassName *uint16
	hIconSm       uintptr
}

type point struct {
	x, y int32
}

type msgStruct struct {
	hwnd    uintptr
	message uint32
	wParam  uintptr
	lParam  uintptr
	time    uint32
	pt      point
}

type notifyIconDataW struct {
	cbSize           uint32
	hWnd             uintptr
	uID              uint32
	uFlags           uint32
	uCallbackMessage uint32
	hIcon            uintptr
	szTip            [128]uint16
	dwState          uint32
	dwStateMask      uint32
	szInfo           [256]uint16
	uVersion         uint32
	szInfoTitle      [64]uint16
	dwInfoFlags      uint32
}

var (
	trayURL  string
	trayHome string
	trayCmd  *exec.Cmd
	trayHWND uintptr
	trayNID  notifyIconDataW
)

func openURL(u string) {
	_ = exec.Command("rundll32.exe", "url.dll,FileProtocolHandler", u).Start()
}

func showTrayMenu(hwnd uintptr) {
	hMenu, _, _ := procCreatePopupMenu.Call()
	if hMenu == 0 {
		return
	}
	defer procDestroyMenu.Call(hMenu)
	openText, _ := syscall.UTF16PtrFromString("打开 Draftfolio 工作台")
	dirText, _ := syscall.UTF16PtrFromString("打开程序目录")
	quitText, _ := syscall.UTF16PtrFromString("完全退出 Draftfolio")
	procAppendMenuW.Call(hMenu, mfString, cmdOpenWeb, uintptr(unsafe.Pointer(openText)))
	procAppendMenuW.Call(hMenu, mfString, cmdOpenDir, uintptr(unsafe.Pointer(dirText)))
	procAppendMenuW.Call(hMenu, mfSeparator, 0, 0)
	procAppendMenuW.Call(hMenu, mfString, cmdQuitApp, uintptr(unsafe.Pointer(quitText)))
	var pt point
	procGetCursorPos.Call(uintptr(unsafe.Pointer(&pt)))
	procSetForegroundWin.Call(hwnd)
	procTrackPopupMenu.Call(hMenu, tpmBottomAlign|tpmLeftAlign, uintptr(pt.x), uintptr(pt.y), 0, hwnd, 0)
}

func trayWndProc(hwnd uintptr, msg uint32, wParam, lParam uintptr) uintptr {
	switch msg {
	case wmTray:
		switch lParam {
		case wmRButtonUp, wmLButtonUp:
			showTrayMenu(hwnd)
		case wmLButtonDbl:
			openURL(trayURL)
		}
		return 0
	case wmCommand:
		switch wParam & 0xffff {
		case cmdOpenWeb:
			openURL(trayURL)
		case cmdOpenDir:
			_ = exec.Command("explorer.exe", trayHome).Start()
		case cmdQuitApp:
			if trayCmd != nil && trayCmd.Process != nil {
				_ = trayCmd.Process.Kill()
			}
			procDestroyWindow.Call(hwnd)
		}
		return 0
	case wmClose:
		procDestroyWindow.Call(hwnd)
		return 0
	case wmDestroy:
		procShellNotifyIconW.Call(nimDelete, uintptr(unsafe.Pointer(&trayNID)))
		procPostQuitMessage.Call(0)
		return 0
	}
	ret, _, _ := procDefWindowProcW.Call(hwnd, uintptr(msg), wParam, lParam)
	return ret
}

func runWithTray(cmd *exec.Cmd, url, home string) error {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()

	trayURL = url
	trayHome = home
	trayCmd = cmd

	hInst, _, _ := procGetModuleHandleW.Call(0)
	className, _ := syscall.UTF16PtrFromString("DraftfolioTrayClass")
	wndTitle, _ := syscall.UTF16PtrFromString("Draftfolio")
	hIcon, _, _ := procLoadIconW.Call(hInst, 1)
	if hIcon == 0 {
		hIcon, _, _ = procLoadIconW.Call(0, idiApplication)
	}

	wc := wndClassExW{
		cbSize:        uint32(unsafe.Sizeof(wndClassExW{})),
		lpfnWndProc:   syscall.NewCallback(trayWndProc),
		hInstance:     hInst,
		hIcon:         hIcon,
		hIconSm:       hIcon,
		lpszClassName: className,
	}
	procRegisterClassExW.Call(uintptr(unsafe.Pointer(&wc)))
	hwnd, _, _ := procCreateWindowExW.Call(
		0,
		uintptr(unsafe.Pointer(className)),
		uintptr(unsafe.Pointer(wndTitle)),
		0, 0, 0, 0, 0, 0, 0, hInst, 0,
	)
	trayHWND = hwnd

	if hwnd != 0 {
		trayNID = notifyIconDataW{
			cbSize:           uint32(unsafe.Sizeof(notifyIconDataW{})),
			hWnd:             hwnd,
			uID:              1,
			uFlags:           nifMessage | nifIcon | nifTip,
			uCallbackMessage: wmTray,
			hIcon:            hIcon,
		}
		tip, _ := syscall.UTF16FromString("Draftfolio · 论文返修工作台（右键菜单可退出）")
		copy(trayNID.szTip[:], tip)
		procShellNotifyIconW.Call(nimAdd, uintptr(unsafe.Pointer(&trayNID)))
	}

	done := make(chan error, 1)
	go func() {
		err := cmd.Wait()
		done <- err
		if hwnd != 0 {
			procPostMessageW.Call(hwnd, wmClose, 0, 0)
		}
	}()

	if hwnd != 0 {
		var m msgStruct
		for {
			r, _, _ := procGetMessageW.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
			if int32(r) <= 0 {
				break
			}
			procTranslateMessage.Call(uintptr(unsafe.Pointer(&m)))
			procDispatchMessageW.Call(uintptr(unsafe.Pointer(&m)))
		}
	}

	err := <-done
	if err != nil && cmd.ProcessState != nil && !cmd.ProcessState.Success() {
		// Killed intentionally via tray Quit menu returns non-zero; treat as clean exit.
		return nil
	}
	return err
}

func unpack() (string, error) {
	root, err := os.UserCacheDir()
	if err != nil {
		return "", err
	}
	root = filepath.Join(root, "Draftfolio", "runtime")
	if err = os.MkdirAll(root, 0700); err != nil {
		return "", err
	}
	dest := filepath.Join(root, fmt.Sprintf("%x", sha256.Sum256(bundle))[:20])
	engine := filepath.Join(dest, "engine.exe")
	if _, err = os.Stat(engine); err == nil {
		return engine, nil
	}
	tmp, err := os.MkdirTemp(root, "install-")
	if err != nil {
		return "", err
	}
	defer os.RemoveAll(tmp)
	z, err := zip.NewReader(bytes.NewReader(bundle), int64(len(bundle)))
	if err != nil {
		return "", err
	}
	for _, file := range z.File {
		if !filepath.IsLocal(file.Name) {
			return "", fmt.Errorf("invalid resource path")
		}
		path := filepath.Join(tmp, file.Name)
		if err = os.MkdirAll(filepath.Dir(path), 0700); err != nil {
			return "", err
		}
		if file.FileInfo().IsDir() {
			continue
		}
		in, e := file.Open()
		if e != nil {
			return "", e
		}
		out, e := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
		if e != nil {
			in.Close()
			return "", e
		}
		_, e = io.Copy(out, in)
		in.Close()
		closeErr := out.Close()
		if e != nil {
			return "", e
		}
		if closeErr != nil {
			return "", closeErr
		}
	}
	if err = os.Rename(tmp, dest); err != nil {
		if _, e := os.Stat(engine); e != nil {
			return "", err
		}
	}
	return engine, nil
}

func run() error {
	self, err := os.Executable()
	if err != nil {
		return err
	}
	home := filepath.Dir(self)
	instance := fmt.Sprintf("%x", sha256.Sum256([]byte(strings.ToLower(home))))[:20]
	client := http.Client{Timeout: 500 * time.Millisecond, Transport: &http.Transport{Proxy: nil}, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	port := ""
	for n := 8766; n < 8786; n++ {
		addr := fmt.Sprintf("127.0.0.1:%d", n)
		listener, e := net.Listen("tcp4", addr)
		if e == nil {
			listener.Close()
			if port == "" {
				port = fmt.Sprint(n)
			}
			continue
		}
		res, e := client.Get("http://" + addr + "/health")
		if e != nil {
			continue
		}
		var health struct{ Instance string }
		json.NewDecoder(io.LimitReader(res.Body, 4096)).Decode(&health)
		res.Body.Close()
		if health.Instance == instance {
			openURL("http://" + addr + "/")
			return nil
		}
	}
	if port == "" {
		return fmt.Errorf("没有可用的本机端口")
	}
	engine, err := unpack()
	if err != nil {
		return err
	}
	noBrowser := len(os.Args) >= 2 && os.Args[1] == "--no-browser"
	args := []string{"--port", port}
	if !noBrowser {
		args = append(args, "--open-browser")
	}
	cmd := exec.Command(engine, args...)
	cmd.Dir = home
	cmd.Env = append(os.Environ(), "DRAFTFOLIO_HOME="+home, "DRAFTFOLIO_INSTANCE="+instance)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
	if err := cmd.Start(); err != nil {
		return err
	}
	if noBrowser {
		return cmd.Wait()
	}
	return runWithTray(cmd, "http://127.0.0.1:"+port+"/", home)
}

func main() {
	if err := run(); err != nil {
		msg, _ := syscall.UTF16PtrFromString("启动失败，请将 Draftfolio.exe 放在可写目录。\n" + err.Error())
		title, _ := syscall.UTF16PtrFromString("Draftfolio")
		procMessageBoxW.Call(0, uintptr(unsafe.Pointer(msg)), uintptr(unsafe.Pointer(title)), 16)
		os.Exit(1)
	}
}
