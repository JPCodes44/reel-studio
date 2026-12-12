---
name: style-8bit-pixel
description: The 8-bit pixel look for narrated Shorts - an original low-resolution world drawn and animated entirely with code, used to make a mechanism easy to follow. Use when a storyboard or reel names this skill or asks for 8-bit, pixel art or retro game style; suits "how things work".
---

# Look: 8-bit pixel animation

A simple pixel world strips a subject down to its mechanism. It is the cheapest of the three looks: there is no
image generation at all, every pixel is code.

## The rules

1. **Every visual is drawn with code.** Sprites, tiles, geometry and effects. No generated images, no borrowed game
   assets, no recognisable game characters or interfaces.
2. **One low internal resolution, scaled up with nearest-neighbour.** For example 270 x 480 becomes 1080 x 1920 with
   a crisp pixel grid. Never mix crisp pixels with blurry scaling.
3. **One limited palette** for the whole Short (about 16 to 32 colours), with one accent colour kept for the thing
   being explained: the stress line, the crack, the pressure.
4. **The mechanism is shown by movement, colour or a cutaway**, not by a wall of text.

## How it is built

- A browser scene (canvas or WebGL) or another code renderer, rendered frame by frame from the frame number so the
  same time always gives the same picture.
- Original low-detail geometry: a generic unbranded aeroplane, a plain metal panel, a simple cabin.
- Pixel-3D is welcome: low-poly shapes rendered at the low resolution, with flat shading.

## Staging

- **Move between scales**: the whole object, then the small detail that answers the question, then back. The viewer
  must always know what the narration is pointing at.
- Hold a new idea long enough to read before moving on.
- Labels are short (one to three words), sit on the pixel grid and match the spoken words. Use them only when they
  help.
- Silhouettes and text must read at the internal resolution: test at 270 x 480, not only at full size.
- A diagram that simplifies physics is labelled "illustrative", never passed off as a measured simulation.

## Captions

A chunky pixel font, upper case, one or two words at a time, large and in the middle of the frame. A year or place
sits in a small boxed label at the top. A verdict word ("GROUNDED") can take a red box of its own.

## Writing the storyboard in this look

- **Look**: name the palette (for example "dusk blues with an orange accent for stress") and the internal resolution.
- Per scene, **What happens** says what moves and what colour change shows the idea; **Text on screen** holds the
  label, if any.
- Leave reference photos out unless they show the real object's shape: nothing is traced.

## Check

- Is the pixel grid crisp in the final MP4, with no blur from scaling?
- Does the accent colour appear only on what is being explained?
- Can the explanation be followed with the sound off?
