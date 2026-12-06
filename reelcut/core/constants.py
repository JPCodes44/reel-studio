"""Fixed numbers and the id tables every part of Reelcut agrees on.

The tables are the C++ app's (src/transitions.cpp, effects.cpp, bodyeffects.cpp,
filters.cpp), so imported projects keep their looks.
"""

WIDTH = 1080
HEIGHT = 1920
FPS_CHOICES = (30, 60)
DEFAULT_FPS = 30
MIN_CLIP_SECONDS = 1 / 30
PHOTO_SECONDS = 2.5
MAX_PHOTO_SECONDS = 30.0
MAX_START_SECONDS = 24 * 3600.0
DEFAULT_ACCENT = "#FFD60A"

# id -> (label, ffmpeg xfade transition name)
TRANSITIONS: dict[str, tuple[str, str]] = {
    "dissolve": ("Dissolve", "fade"),
    "dip-black": ("Dip to Black", "fadeblack"),
    "flash": ("Flash", "fadewhite"),
    "fade-grey": ("Fade Through Grey", "fadegrays"),
    "wipe-left": ("Wipe Left", "wipeleft"),
    "wipe-up": ("Wipe Up", "wipeup"),
    "slide-left": ("Slide Left", "slideleft"),
    "slide-up": ("Slide Up", "slideup"),
    "cover-left": ("Cover", "coverleft"),
    "iris": ("Iris", "circleopen"),
    "clock": ("Clock", "radial"),
    "zoom": ("Zoom", "zoomin"),
    "pixelate": ("Pixelate", "pixelize"),
    "blur": ("Blur", "hblur"),
    "squeeze": ("Squeeze", "squeezeh"),
}
TRANSITION_DEFAULT_SECONDS = 0.5
TRANSITION_MIN_SECONDS = 0.1
TRANSITION_MAX_SECONDS = 2.0

EFFECTS: dict[str, str] = {
    "shake": "Shake",
    "zoom-pulse": "Zoom Pulse",
    "strobe": "Strobe",
    "vhs": "VHS",
    "rgb-split": "RGB Split",
    "glitch": "Glitch",
    "vignette": "Vignette",
    "blur": "Blur",
    "grain": "Film Grain",
    "mono-flicker": "Mono Flicker",
    "invert": "Invert",
    "mirror": "Mirror",
    "light-trails": "Light Trails",
}
EFFECT_DEFAULT_SECONDS = 1.5

BODY_EFFECTS: dict[str, str] = {
    "background-blur": "Background Blur",
    "color-pop": "Color Pop",
    "spotlight": "Spotlight",
    "neon-outline": "Neon Outline",
    "backdrop": "Backdrop",
}

FILTERS: dict[str, str] = {
    "daylight": "Daylight",
    "golden-hour": "Golden Hour",
    "harbor": "Harbor",
    "faded-print": "Faded Print",
    "silver": "Silver",
    "charcoal": "Charcoal",
    "sepia-ink": "Sepia Ink",
    "night-city": "Night City",
    "mint": "Mint",
    "rosewater": "Rosewater",
    "desert": "Desert",
    "arctic": "Arctic",
    "moss": "Moss",
    "copper": "Copper",
    "overcast": "Overcast",
    "punch": "Punch",
    "lavender-haze": "Lavender Haze",
    "cross-process": "Cross Process",
    "bleach-bypass": "Bleach Bypass",
    "cozy": "Cozy",
}

MOTIONS = ("none", "zoom-in", "zoom-out", "pan-left", "pan-right")
ANIMATIONS = ("none", "fade", "pop", "slide")
TEXT_STYLES = ("plain", "fisheye")
ALIGNS = ("left", "center", "right")
CAPTION_STYLES = ("highlight", "pop", "bold", "box")
PLATFORMS = ("instagram", "facebook", "youtube", "tiktok")
