Please check that my BlockFrame setup works. The starter kit is in {{KIT}}.

1. Read {{KIT}}/CLAUDE.md. Blender is set in config/pipeline.json; tell me the version. Run it in background mode with a Python script. No plugin is needed.
2. Tell me which graphics card and how much RAM I have, and whether Blender can use the graphics card for rendering (Eevee on the GPU).
3. Run the kit's test: ./run_blender.sh scripts/test_render.py --samples 24
4. Show me output/test/lineup.png and output/test/street.png next to reference/lineup.png and reference/street.png and tell me if anything is missing or different.
If something fails, read the traceback and fix the environment (path, Blender version), not the pipeline code. The kit asks for Blender 5.2+; if 5.0.1 breaks on a compositor call, download the current Blender from blender.org into ~/tools/blender-dl and point config/pipeline.json at it.
