from pathlib import Path
from PIL import Image, ImageDraw

im = Image.new('RGBA', (1024,1024))
d = ImageDraw.Draw(im)
d.rounded_rectangle((12,12,1012,1012), radius=228, fill='#095650')
d.rounded_rectangle((173,134,808,875),radius=80,fill='#f7fffb')
for y,w in [(280,370),(416,285),(552,182)]:
    d.rounded_rectangle((278,y,278+w,y+61),30,'#095650')
d.line([(402,757),(558,888),(912,483)],fill='#095650',width=200,joint='curve')
d.line([(402,757),(558,888),(912,483)],fill='#ffbf52',width=108,joint='curve')
im.save(Path(__file__).with_name('Draftfolio.ico'),sizes=[(i,i) for i in (16,20,24,32,40,48,64,128,256)])
