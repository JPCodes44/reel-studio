"""Video effects and body effects as filter chains. Ports of src/effects.cpp and src/bodyeffects.cpp."""

from __future__ import annotations

from .. import constants as C
from ..model import Clip, Effect
from .util import num, qround

W, H = C.WIDTH, C.HEIGHT


def effect_chain(e: Effect, in_label: str, out_label: str, serial: int, fps: int) -> list[str]:
    i = min(max(e.intensity, 0.0), 1.0)
    s = min(max(e.speed, 0.0), 1.0)
    T = f"(t-{num(e.start)})"
    base, work, done = f"[fxb{serial}]", f"[fxw{serial}]", f"[fxd{serial}]"
    enable = f"between(t,{num(e.start)},{num(e.end)})"
    k = e.kind
    if k == "shake":
        amp, freq = 10 + 40 * i, 12 + 40 * s
        chain = (f"scale={qround(W * 1.1) // 2 * 2}:{qround(H * 1.1) // 2 * 2},crop={W}:{H}:"
                 f"x='(iw-ow)/2+{num(amp)}*sin({T}*{num(freq)})':y='(ih-oh)/2+{num(amp)}*cos({T}*{num(freq)}*1.37)'")
    elif k == "zoom-pulse":
        depth, rate = 0.05 + 0.25 * i, 0.5 + 3.5 * s
        chain = (f"zoompan=z='1+{num(depth)}*abs(sin(PI*{num(rate)}*(in_time-{num(e.start)})))':"
                 f"x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={W}x{H}:fps={fps}")
    elif k == "strobe":
        rate = 1 + 7 * s
        chain = f"eq=brightness='{num(0.2 + 0.6 * i)}*exp(-pow(mod({T}*{num(rate)},1)*6,2))':eval=frame"
    elif k == "vhs":
        shift = max(1, qround(3 + 9 * i))
        chain = (f"rgbashift=rh={shift}:bh=-{shift},eq=saturation=1.25,noise=alls={qround(8 + 22 * i)}:allf=t,"
                 f"drawgrid=w=iw:h=4:t=1:color=black@{num(0.15 + 0.35 * i, 2)}")
    elif k == "rgb-split":
        shift = max(1, qround(6 + 30 * i))
        chain = f"rgbashift=rh=-{shift}:bh={shift}:gv={shift // 3}"
    elif k == "glitch":
        amp, rate = 30 + 120 * i, 4 + 20 * s
        chain = (f"scale={qround(W * 1.2) // 2 * 2}:{qround(H * 1.1) // 2 * 2},crop={W}:{H}:"
                 f"x='(iw-ow)/2+{num(amp)}*(random(1)-0.5)*gt(random(2),0.6)':"
                 f"y='(ih-oh)/2+{num(amp / 3)}*gt(mod({T}*{num(rate)},1),0.85)',"
                 f"rgbashift=rh={qround(4 + 12 * i)}:bh=-{qround(4 + 12 * i)}")
    elif k == "vignette":
        chain = f"vignette=angle={num(0.25 + 0.55 * i, 3)}"
    elif k == "blur":
        chain = f"gblur=sigma={num(2 + 28 * i, 1)}"
    elif k == "grain":
        chain = f"noise=alls={qround(6 + 34 * i)}:allf=t+u"
    elif k == "mono-flicker":
        rate = 1 + 9 * s
        chain = f"hue=s=0,eq=contrast={num(1.0 + 0.4 * i)}"
        enable += f"*lt(mod({T}*{num(rate)},1),0.5)"
    elif k == "invert":
        mix = f"'val+{num(i, 3)}*(maxval-2*val)'"
        chain = f"lutrgb=r={mix}:g={mix}:b={mix},format=yuv420p"
    elif k == "mirror":
        n = serial
        return [f"{in_label}split[fxm{n}][fxs{n}]", f"[fxs{n}]crop=iw/2:ih:0:0,split[fxl{n}][fxr{n}]",
                f"[fxr{n}]hflip[fxf{n}]", f"[fxl{n}][fxf{n}]hstack{done}",
                f"[fxm{n}]{done}overlay=enable='{enable}'{out_label}"]
    elif k == "light-trails":
        chain = f"lagfun=decay={num(0.9 + 0.08 * i, 3)}"
    else:
        return [f"{in_label}null{out_label}"]
    return [f"{in_label}split{base}{work}", f"{work}{chain}{done}", f"{base}{done}overlay=enable='{enable}'{out_label}"]


def body_statements(clip: Clip, in_label: str, mask_label: str, out_label: str, serial: int, fps: int) -> list[str]:
    a = min(max(clip.body_amount, 0.0), 1.0)
    n = str(serial)
    # maskedmerge weights each plane by the mask's same plane, so everything meets in planar RGB.
    clock = f"fps={fps},settb=1/{fps}"
    s = [f"{mask_label}setpts=PTS-STARTPTS,{clock},scale={W}:{H}:flags=bicubic,format=gbrp[bmask{n}]"]
    if clip.body == "neon-outline":
        gain = num(2.0 + 6.0 * a, 2)
        s.append(f"{in_label}settb=1/{fps},format=gbrp,split[bpic{n}][bcol{n}]")
        s.append(f"[bcol{n}]lutrgb=r=0:g=235:b=255,format=gbrp[bneon{n}]")
        s.append(f"[bmask{n}]edgedetect=low=0.05:high=0.2,gblur=sigma={num(3 + 6 * a, 1)},"
                 f"lutrgb=r='min(val*{gain},255)':g='min(val*{gain},255)':b='min(val*{gain},255)',format=gbrp[bglow{n}]")
        s.append(f"[bpic{n}][bneon{n}][bglow{n}]maskedmerge,format=yuv420p,{clock}{out_label}")
        return s
    if clip.body == "background-blur":
        background = f"gblur=sigma={num(4 + 36 * a, 1)}"
    elif clip.body == "color-pop":
        background = f"hue=s={num(1.0 - a, 3)}"
    elif clip.body == "spotlight":
        background = f"eq=brightness={num(-0.35 * a, 3)}:saturation={num(1.0 - 0.5 * a, 3)}"
    else:  # backdrop: the background fades to a deep blue-grey
        background = (f"lutrgb=r='val*{num(1.0 - a, 3)}+{num(24 * a, 1)}':g='val*{num(1.0 - a, 3)}+{num(26 * a, 1)}':"
                      f"b='val*{num(1.0 - a, 3)}+{num(40 * a, 1)}'")
    s.append(f"{in_label}settb=1/{fps},format=gbrp,split[bpic{n}][bback{n}]")
    s.append(f"[bback{n}]{background},format=gbrp[bbg{n}]")
    s.append(f"[bbg{n}][bpic{n}][bmask{n}]maskedmerge,format=yuv420p,{clock}{out_label}")
    return s
