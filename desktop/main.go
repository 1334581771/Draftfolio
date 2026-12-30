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
	"strings"
	"syscall"
	"time"
	"unsafe"
)

//go:embed engine.zip
var bundle []byte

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
			return exec.Command("rundll32.exe", "url.dll,FileProtocolHandler", "http://"+addr+"/").Start()
		}
	}
	if port == "" {
		return fmt.Errorf("没有可用的本机端口")
	}
	engine, err := unpack()
	if err != nil {
		return err
	}
	args := []string{"--port", port}
	if len(os.Args) < 2 || os.Args[1] != "--no-browser" {
		args = append(args, "--open-browser")
	}
	cmd := exec.Command(engine, args...)
	cmd.Dir = home
	cmd.Env = append(os.Environ(), "DRAFTFOLIO_HOME="+home, "DRAFTFOLIO_INSTANCE="+instance)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
	return cmd.Run()
}
func main() {
	if err := run(); err != nil {
		msg, _ := syscall.UTF16PtrFromString("启动失败，请将 Draftfolio.exe 放在可写目录。\n" + err.Error())
		title, _ := syscall.UTF16PtrFromString("Draftfolio")
		syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW").Call(0, uintptr(unsafe.Pointer(msg)), uintptr(unsafe.Pointer(title)), 16)
		os.Exit(1)
	}
}
