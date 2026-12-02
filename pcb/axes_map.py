"""Picture: which stepper axis is where on the driver board and the controller board -> pcb/axes_map.png.
The etched boards have no silkscreen, so this is the map. Run: python pcb/axes_map.py (needs Pillow)."""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
drv = Image.open(os.path.join(HERE, 'drivers', 'drivers_top.png')).convert('RGBA')
ctl = Image.open(os.path.join(HERE, 'controller', 'controller_top.png')).convert('RGBA')
F = 'C:/Windows/Fonts/arialbd.ttf'
big, mid, sml = ImageFont.truetype(F, 64), ImageFont.truetype(F, 36), ImageFont.truetype(F, 28)
COL = {'X': (230, 60, 50), 'Y': (40, 110, 230), 'W': (40, 170, 70)}

TOP, GAP = 150, 40
W_LAB = 560
W = drv.width + W_LAB + GAP + ctl.width + 40
H = TOP + max(drv.height, ctl.height) + 230
im = Image.new('RGB', (W, H), 'white')
im.paste(drv, (0, TOP), drv)                 # transparent render background -> white
cx0 = drv.width + W_LAB + GAP
im.paste(ctl, (cx0, TOP), ctl)
ov = Image.new('RGBA', im.size, (0, 0, 0, 0))
o = ImageDraw.Draw(ov)
d = ImageDraw.Draw(im)

d.text((30, 20), 'Stepper axes on the boards (component side up, as built)', font=big, fill='black')
d.text((30, 95), 'Driver board: one TMC2209 module per row. Copper is underneath; this is the side with the sockets.',
       font=sml, fill=(60, 60, 60))

# driver board rows: (axis, y0, y1, socket, signal plug, motor plug, address, motor)
rows = [('X', 325, 640, 'U1', 'J1', 'J4', 0, 'X motor (17HS16, on the post:\nmoves the wrist along the boom)'),
        ('Y', 710, 1025, 'U2', 'J2', 'J5', 2, 'Y motor (17HS16, on the base:\nmoves the post along the Y beam)'),
        ('W', 1095, 1410, 'U3', 'J3', 'J6', 3, 'Wrist motor (pancake 17HS4023S:\nturns the magnet)')]
for ax, y0, y1, u, js, jm, addr, mot in rows:
    c = COL[ax]
    o.rectangle([335, TOP + y0, 905, TOP + y1], fill=c + (60,), outline=c + (255,), width=8)
    name = 'WRIST' if ax == 'W' else ax
    lx = drv.width + 20
    d.text((lx, TOP + y0 + 5), name, font=big, fill=c)
    d.text((lx, TOP + y0 + 85), '%s = driver module\n%s = signals from controller\n%s = motor plug\nUART address %d' % (u, js, jm, addr),
           font=sml, fill='black', spacing=6)
    d.text((lx, TOP + y0 + 230), mot, font=sml, fill=c, spacing=4)
    o.line([(905, TOP + (y0 + y1) // 2), (lx - 10, TOP + (y0 + y1) // 2)], fill=c + (255,), width=6)

# controller: the as-built cables cross J1 and J3 (wiring.md section 2); the firmware swaps the pins to match
crows = [('W', 268, 500, 'J1 -> driver J3\n= WRIST', 'board text says\n"X driver": cables\ncrossed, pins.h\nswaps it'),
         ('Y', 512, 742, 'J2 -> driver J2\n= Y', ''),
         ('X', 755, 985, 'J3 -> driver J1\n= X', 'board text says\n"W driver"')]
for ax, y0, y1, t1, t2 in crows:
    c = COL[ax]
    o.rectangle([cx0 + 165, TOP + y0, cx0 + 268, TOP + y1], fill=c + (70,), outline=c + (255,), width=8)
    tx, ty = cx0 + 290, TOP + y0 + 15
    o.rectangle([tx - 10, ty - 10, tx + 310, ty + (205 if t2 else 80)], fill=(255, 255, 255, 235))

im = Image.alpha_composite(im.convert('RGBA'), ov).convert('RGB')
d = ImageDraw.Draw(im)
# redraw the label text on top of the overlay boxes
for ax, y0, y1, t1, t2 in crows:
    c = COL[ax]; tx, ty = cx0 + 290, TOP + y0 + 15
    d.text((tx, ty), t1, font=sml, fill=c)
    if t2:
        d.text((tx, ty + 85), t2, font=ImageFont.truetype(F, 24), fill='black', spacing=4)
yb = TOP + max(drv.height, ctl.height) + 25
d.text((30, yb), 'Motor plug order 2B, 2A, 1A, 1B. If a motor turns the wrong way: "dir x" in the firmware (no rewiring).',
       font=sml, fill='black')
d.text((30, yb + 45), 'If a motor only buzzes: its two coils are mixed. Find the pairs with a multimeter (a few ohms = one coil) and keep each pair together.',
       font=sml, fill='black')
d.text((30, yb + 90), 'Never plug or unplug a motor while the drive power is on: it kills the TMC2209.', font=sml, fill=(200, 0, 0))
d.text((cx0, yb + 135), 'Firmware: include/pins.h, wiring.md section 2, pcb/split_boards.md', font=ImageFont.truetype(F, 24), fill=(90, 90, 90))
out = os.path.join(HERE, 'axes_map.png')
im.save(out)
print(out, im.size)
