# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running the Game

```bash
.game-venv/bin/python3.12 geometry_dash.py
```

The virtual environment at `.game-venv/` has Pygame installed. There are no tests, linters, or build steps.

## Architecture

Single-file game (`geometry_dash.py`, ~430 lines). Python 3.12 + Pygame. No external assets — all visuals are drawn with Pygame primitives (polygons, rects, circles, arcs).

**Three classes:**
- `Player` — position, velocity, 3-phase jump system (normal → boost → float), rotated cube drawing
- `Obstacle` — polymorphic: `kind` field selects between spike, pillar, ceiling_spike, ceiling_pillar, turtle. Each kind has its own draw method and hitbox logic within the same class.
- `Game` — main loop, spawning, event handling, collision detection, drawing. Uses three independent spawn trackers (`_next_obstacle_x`, `_next_ceiling_x`, `_next_turtle_x`) to control obstacle density.

**Jump mechanics are non-trivial:** tap jumps normally, holding during first 12 frames adds boost, continued holding after boost phase enters float mode (rises indefinitely). Releasing at any point restores normal gravity. This is controlled by `jump_hold_timer` and `floating` state in `Player.update()`.

## Key Conventions

- All tunable values are constants at the top of the file (screen dimensions, colors, physics, obstacle params)
- Hitboxes are intentionally smaller than visual size (margin-based) for forgiving collision
- Scroll speed increases by `SPEED_INCREASE` per frame — difficulty ramps continuously
- Ground is at `GROUND_Y` (420px), leaving 80px for the ground area
