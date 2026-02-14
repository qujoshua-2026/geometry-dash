#!/usr/bin/env python3
"""Geometry Dash clone — auto-scrolling platformer with Pygame."""

import math
import random
import sys

import pygame

# ── Constants ────────────────────────────────────────────────────────────────

SCREEN_WIDTH = 900
SCREEN_HEIGHT = 500
FPS = 60

# Colors (neon on dark)
BG_COLOR = (15, 15, 30)
GROUND_COLOR = (0, 200, 255)
GROUND_LINE_COLOR = (0, 120, 180)
PLAYER_COLOR = (0, 255, 100)
PLAYER_OUTLINE = (0, 180, 70)
SPIKE_COLOR = (255, 50, 50)
SPIKE_OUTLINE = (200, 30, 30)
PILLAR_COLOR = (255, 130, 0)
PILLAR_OUTLINE = (200, 100, 0)
TEXT_COLOR = (255, 255, 255)
SCORE_COLOR = (0, 255, 200)
GAMEOVER_COLOR = (255, 60, 60)
STAR_COLOR = (100, 100, 160)
CEILING_COLOR = (180, 50, 255)
CEILING_OUTLINE = (130, 30, 200)
TURTLE_COLOR = (50, 200, 50)
TURTLE_SHELL = (30, 140, 30)
TURTLE_HEAD = (80, 220, 80)
TURTLE_SPEED = 1.5  # extra leftward speed on top of scroll

# Physics
GRAVITY = 0.8
JUMP_VELOCITY = -13
GROUND_Y = SCREEN_HEIGHT - 80
PLAYER_SIZE = 40
PLAYER_X = 120

# Scrolling
BASE_SCROLL_SPEED = 5
SPEED_INCREASE = 0.0004  # per frame

# Obstacles
MIN_OBSTACLE_GAP = 250
MAX_OBSTACLE_GAP = 450
SPIKE_SIZE = 40
PILLAR_WIDTH = 40


# ── Player ───────────────────────────────────────────────────────────────────

class Player:
    HOLD_BOOST_FRAMES = 12  # how many frames holding adds boost
    HOLD_BOOST = -0.5       # upward force per frame while holding
    FLOAT_LIFT = -0.4       # upward force while floating

    def __init__(self):
        self.x = PLAYER_X
        self.y = GROUND_Y - PLAYER_SIZE
        self.vy = 0.0
        self.on_ground = True
        self.rotation = 0.0  # visual rotation in degrees
        self.jump_hold_timer = 0
        self.floating = False

    def jump(self):
        if self.on_ground:
            self.vy = JUMP_VELOCITY
            self.on_ground = False
            self.jump_hold_timer = 0
            self.floating = False

    def update(self, holding_jump=False):
        if not self.on_ground and holding_jump:
            if self.jump_hold_timer < self.HOLD_BOOST_FRAMES:
                # Phase 1: boost during early jump
                self.vy += self.HOLD_BOOST
                self.jump_hold_timer += 1
                self.vy += GRAVITY
            else:
                # Phase 2: float — rise upward, no height limit
                self.floating = True
                self.vy = self.vy * 0.7 + self.FLOAT_LIFT
        else:
            self.floating = False
            self.vy += GRAVITY

        self.y += self.vy

        # Clamp to screen top
        if self.y < 0:
            self.y = 0
            self.vy = 0

        if self.y >= GROUND_Y - PLAYER_SIZE:
            self.y = GROUND_Y - PLAYER_SIZE
            self.vy = 0
            self.on_ground = True
            self.jump_hold_timer = 0
            # Snap rotation to nearest 90°
            self.rotation = round(self.rotation / 90) * 90

        if not self.on_ground:
            self.rotation -= 5  # spin while airborne

    def get_rect(self):
        # Slightly smaller hitbox for fairness
        margin = 4
        return pygame.Rect(
            self.x + margin, self.y + margin,
            PLAYER_SIZE - margin * 2, PLAYER_SIZE - margin * 2,
        )

    def draw(self, surface):
        # Draw rotated cube
        cx = self.x + PLAYER_SIZE // 2
        cy = self.y + PLAYER_SIZE // 2
        half = PLAYER_SIZE // 2

        angle_rad = math.radians(self.rotation)
        cos_a = math.cos(angle_rad)
        sin_a = math.sin(angle_rad)

        corners = []
        for dx, dy in [(-half, -half), (half, -half), (half, half), (-half, half)]:
            rx = cx + dx * cos_a - dy * sin_a
            ry = cy + dx * sin_a + dy * cos_a
            corners.append((rx, ry))

        pygame.draw.polygon(surface, PLAYER_COLOR, corners)
        pygame.draw.polygon(surface, PLAYER_OUTLINE, corners, 3)

        # Inner diamond decoration
        inner = half * 0.45
        inner_corners = []
        for dx, dy in [(0, -inner), (inner, 0), (0, inner), (-inner, 0)]:
            rx = cx + dx * cos_a - dy * sin_a
            ry = cy + dx * sin_a + dy * cos_a
            inner_corners.append((rx, ry))
        pygame.draw.polygon(surface, PLAYER_OUTLINE, inner_corners, 2)


# ── Obstacles ────────────────────────────────────────────────────────────────

class Obstacle:
    def __init__(self, x, kind="spike"):
        self.x = x
        self.kind = kind
        self.extra_speed = 0.0  # additional movement speed (for turtles)
        if kind == "spike":
            self.width = SPIKE_SIZE
            self.height = SPIKE_SIZE
        elif kind == "pillar":
            self.height = random.choice([PLAYER_SIZE, PLAYER_SIZE * 2, PLAYER_SIZE * 3, int(PLAYER_SIZE * 3.5)])
            self.width = PILLAR_WIDTH
        elif kind == "ceiling_spike":
            self.width = int(SPIKE_SIZE * 1.5)
            self.height = int(SPIKE_SIZE * 1.5)
        elif kind == "ceiling_pillar":
            self.height = random.choice([PLAYER_SIZE * 4, PLAYER_SIZE * 5, PLAYER_SIZE * 6])
            self.width = int(PILLAR_WIDTH * 1.5)
        elif kind == "turtle":
            self.width = 50
            self.height = 30
            self.extra_speed = TURTLE_SPEED
            self.leg_frame = 0  # animation counter

    def get_rect(self):
        if self.kind == "spike":
            margin = 8
            return pygame.Rect(
                self.x + margin,
                GROUND_Y - self.height + margin,
                self.width - margin * 2,
                self.height - margin,
            )
        elif self.kind == "ceiling_spike":
            margin = 8
            return pygame.Rect(
                self.x + margin,
                0,
                self.width - margin * 2,
                self.height - margin,
            )
        elif self.kind == "ceiling_pillar":
            return pygame.Rect(self.x, 0, self.width, self.height)
        elif self.kind == "turtle":
            return pygame.Rect(self.x + 4, GROUND_Y - self.height + 4, self.width - 8, self.height - 4)
        return pygame.Rect(self.x, GROUND_Y - self.height, self.width, self.height)

    def draw(self, surface):
        if self.kind == "spike":
            base_y = GROUND_Y
            points = [
                (self.x + self.width // 2, base_y - self.height),
                (self.x, base_y),
                (self.x + self.width, base_y),
            ]
            pygame.draw.polygon(surface, SPIKE_COLOR, points)
            pygame.draw.polygon(surface, SPIKE_OUTLINE, points, 2)
        elif self.kind == "ceiling_spike":
            points = [
                (self.x + self.width // 2, self.height),  # tip pointing down
                (self.x, 0),                                # top-left
                (self.x + self.width, 0),                   # top-right
            ]
            pygame.draw.polygon(surface, CEILING_COLOR, points)
            pygame.draw.polygon(surface, CEILING_OUTLINE, points, 2)
        elif self.kind == "ceiling_pillar":
            rect = pygame.Rect(self.x, 0, self.width, self.height)
            pygame.draw.rect(surface, CEILING_COLOR, rect)
            pygame.draw.rect(surface, CEILING_OUTLINE, rect, 3)
            for gy in range(0, self.height, PLAYER_SIZE):
                pygame.draw.line(surface, CEILING_OUTLINE, (self.x, gy), (self.x + self.width, gy), 1)
        elif self.kind == "turtle":
            self.leg_frame += 1
            ty = GROUND_Y - self.height
            # Shell (ellipse)
            shell_rect = pygame.Rect(self.x + 5, ty, self.width - 10, self.height - 8)
            pygame.draw.ellipse(surface, TURTLE_SHELL, shell_rect)
            pygame.draw.ellipse(surface, TURTLE_COLOR, shell_rect, 2)
            # Shell pattern
            pygame.draw.arc(surface, TURTLE_COLOR, shell_rect, 0.5, 2.6, 2)
            # Head (circle, left side since turtle walks left)
            head_x = int(self.x + 2)
            head_y = ty + 4
            pygame.draw.circle(surface, TURTLE_HEAD, (head_x, head_y), 7)
            pygame.draw.circle(surface, TURTLE_SHELL, (head_x, head_y), 7, 2)
            # Eye
            pygame.draw.circle(surface, (0, 0, 0), (head_x - 2, head_y - 2), 2)
            # Legs (animated)
            leg_offset = 3 if (self.leg_frame // 8) % 2 == 0 else -3
            for lx in [self.x + 12, self.x + self.width - 12]:
                pygame.draw.line(surface, TURTLE_COLOR, (lx, GROUND_Y - 8), (lx + leg_offset, GROUND_Y), 3)
        else:
            rect = pygame.Rect(self.x, GROUND_Y - self.height, self.width, self.height)
            pygame.draw.rect(surface, PILLAR_COLOR, rect)
            pygame.draw.rect(surface, PILLAR_OUTLINE, rect, 3)
            for gy in range(0, self.height, PLAYER_SIZE):
                py = GROUND_Y - gy
                pygame.draw.line(surface, PILLAR_OUTLINE, (self.x, py), (self.x + self.width, py), 1)


# ── Game ─────────────────────────────────────────────────────────────────────

class Game:
    def __init__(self):
        pygame.init()
        self.screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
        pygame.display.set_caption("Geometry Dash")
        self.clock = pygame.time.Clock()
        self.font_big = pygame.font.SysFont("Arial", 48, bold=True)
        self.font_med = pygame.font.SysFont("Arial", 28)
        self.font_small = pygame.font.SysFont("Arial", 20)

        # Background stars (static)
        self.stars = [(random.randint(0, SCREEN_WIDTH), random.randint(0, GROUND_Y - 20)) for _ in range(60)]

        self.reset()

    def reset(self):
        self.player = Player()
        self.obstacles: list[Obstacle] = []
        self.scroll_speed = BASE_SCROLL_SPEED
        self.distance = 0.0
        self.game_over = False
        self.ground_offset = 0.0
        self._next_obstacle_x = SCREEN_WIDTH + 200
        self._next_ceiling_x = SCREEN_WIDTH + 400
        self._next_turtle_x = SCREEN_WIDTH + 600

    # ── obstacle spawning ────────────────────────────────────────────────

    def spawn_obstacles(self):
        # Ground obstacles
        while self._next_obstacle_x < SCREEN_WIDTH + 600:
            kind = random.choice(["spike", "spike", "pillar"])
            self.obstacles.append(Obstacle(self._next_obstacle_x, kind))
            gap = random.randint(MIN_OBSTACLE_GAP, MAX_OBSTACLE_GAP)
            self._next_obstacle_x += gap

        # Ceiling obstacles (less frequent)
        while self._next_ceiling_x < SCREEN_WIDTH + 600:
            kind = random.choice(["ceiling_spike", "ceiling_pillar"])
            self.obstacles.append(Obstacle(self._next_ceiling_x, kind))
            gap = random.randint(MIN_OBSTACLE_GAP + 100, MAX_OBSTACLE_GAP + 200)
            self._next_ceiling_x += gap

        # Turtles (occasional)
        while self._next_turtle_x < SCREEN_WIDTH + 600:
            self.obstacles.append(Obstacle(self._next_turtle_x, "turtle"))
            gap = random.randint(MAX_OBSTACLE_GAP + 200, MAX_OBSTACLE_GAP + 500)
            self._next_turtle_x += gap

    # ── event handling ───────────────────────────────────────────────────

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    return False
                if self.game_over:
                    if event.key == pygame.K_r:
                        self.reset()
                else:
                    if event.key in (pygame.K_SPACE, pygame.K_UP, pygame.K_w):
                        self.player.jump()
            if event.type == pygame.MOUSEBUTTONDOWN and not self.game_over:
                self.player.jump()
        return True

    # ── update ───────────────────────────────────────────────────────────

    def update(self):
        if self.game_over:
            return

        keys = pygame.key.get_pressed()
        mouse = pygame.mouse.get_pressed()
        holding_jump = keys[pygame.K_SPACE] or keys[pygame.K_UP] or keys[pygame.K_w] or mouse[0]
        self.player.update(holding_jump)
        self.scroll_speed += SPEED_INCREASE
        self.distance += self.scroll_speed
        self.ground_offset = (self.ground_offset + self.scroll_speed) % 40

        # Move obstacles
        for obs in self.obstacles:
            obs.x -= self.scroll_speed + obs.extra_speed

        # Remove off-screen obstacles
        self.obstacles = [o for o in self.obstacles if o.x + o.width > -50]

        # Update next-obstacle trackers
        self._next_obstacle_x -= self.scroll_speed
        self._next_ceiling_x -= self.scroll_speed
        self._next_turtle_x -= self.scroll_speed

        # Spawn new ones
        self.spawn_obstacles()

        # Collision
        player_rect = self.player.get_rect()
        for obs in self.obstacles:
            if player_rect.colliderect(obs.get_rect()):
                self.game_over = True
                break

    # ── draw ─────────────────────────────────────────────────────────────

    def draw(self):
        self.screen.fill(BG_COLOR)

        # Stars
        for sx, sy in self.stars:
            pygame.draw.circle(self.screen, STAR_COLOR, (sx, sy), 1)

        # Ground
        pygame.draw.rect(self.screen, GROUND_COLOR, (0, GROUND_Y, SCREEN_WIDTH, SCREEN_HEIGHT - GROUND_Y))
        # Ground grid lines
        for gx in range(-40, SCREEN_WIDTH + 40, 40):
            x = gx - self.ground_offset
            pygame.draw.line(self.screen, GROUND_LINE_COLOR, (x, GROUND_Y), (x, SCREEN_HEIGHT), 1)
        # Horizontal ground line
        pygame.draw.line(self.screen, (255, 255, 255), (0, GROUND_Y), (SCREEN_WIDTH, GROUND_Y), 2)

        # Obstacles
        for obs in self.obstacles:
            obs.draw(self.screen)

        # Player
        self.player.draw(self.screen)

        # Score
        score = int(self.distance // 10)
        score_surf = self.font_med.render(f"{score}", True, SCORE_COLOR)
        self.screen.blit(score_surf, (SCREEN_WIDTH - score_surf.get_width() - 20, 20))

        # Speed indicator
        speed_pct = int((self.scroll_speed / BASE_SCROLL_SPEED - 1) * 100)
        if speed_pct > 0:
            speed_surf = self.font_small.render(f"+{speed_pct}% speed", True, (180, 180, 180))
            self.screen.blit(speed_surf, (SCREEN_WIDTH - speed_surf.get_width() - 20, 55))

        # Game over overlay
        if self.game_over:
            # Dim overlay
            overlay = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
            overlay.fill((0, 0, 0, 150))
            self.screen.blit(overlay, (0, 0))

            go_surf = self.font_big.render("GAME OVER", True, GAMEOVER_COLOR)
            self.screen.blit(go_surf, (SCREEN_WIDTH // 2 - go_surf.get_width() // 2, SCREEN_HEIGHT // 2 - 60))

            score_surf2 = self.font_med.render(f"Score: {score}", True, TEXT_COLOR)
            self.screen.blit(score_surf2, (SCREEN_WIDTH // 2 - score_surf2.get_width() // 2, SCREEN_HEIGHT // 2))

            restart_surf = self.font_small.render("Press R to restart  |  ESC to quit", True, (180, 180, 180))
            self.screen.blit(restart_surf, (SCREEN_WIDTH // 2 - restart_surf.get_width() // 2, SCREEN_HEIGHT // 2 + 45))

        pygame.display.flip()

    # ── main loop ────────────────────────────────────────────────────────

    def run(self):
        running = True
        while running:
            running = self.handle_events()
            self.update()
            self.draw()
            self.clock.tick(FPS)
        pygame.quit()


# ── Entry point ──────────────────────────────────────────────────────────────

def main():
    game = Game()
    game.run()


if __name__ == "__main__":
    main()
