#!/usr/bin/env python3
"""
JARVIS AI - Jarvis Visuals Module
==================================
Advanced visual effects for the JARVIS interface.

Features:
- Neon glow effects
- Animated particles
- Energy rings
- Holographic distortion
- Scanning animations
- Finger trail effects
"""

import cv2
import numpy as np
from typing import Dict, List, Tuple, Optional
from collections import deque

from utils import Logger, ColorPalette, interpolate_color


class JarvisVisuals:
    """
    Advanced visual effects class for JARVIS AI.
    
    Creates cinematic visual effects inspired by Iron Man's JARVIS:
    - Neon glows and energy effects
    - Particle systems
    - Animated rings and circles
    - Finger trails
    - Holographic distortions
    """
    
    def __init__(self):
        """Initialize Jarvis Visuals."""
        self.logger = Logger("JarvisVisuals")
        
        # Trail history for fingers
        self.trail_history: Dict[int, deque] = {}
        self.max_trail_length = 20
        
        # Particle system
        self.particles: List[Dict] = []
        self.max_particles = 50
        
        # Animation state
        self.frame_count = 0
        self.ring_angles = [0, 0, 0]
        
        # Effect toggles
        self.show_trails = True
        self.show_particles = True
        self.show_rings = True
        self.show_glow = True
        
        self.logger.info("Jarvis Visuals initialized")
        
    def apply_effects(self, frame: np.ndarray, hand_data: Dict) -> np.ndarray:
        """
        Apply all visual effects to the frame.
        
        Args:
            frame: Input video frame
            hand_data: Hand tracking data
            
        Returns:
            Frame with effects applied
        """
        self.frame_count += 1
        output = frame.copy()
        h, w = output.shape[:2]
        
        # Create effects layer
        effects_layer = np.zeros_like(output)
        
        # Apply effects
        if self.show_rings:
            self._draw_animated_rings(effects_layer, w, h)
            
        if self.show_particles:
            self._update_and_draw_particles(effects_layer, w, h)
            
        if hand_data.get('hands_detected', 0) > 0:
            if self.show_trails:
                self._draw_finger_trails(effects_layer, hand_data)
                
            if self.show_glow:
                self._draw_hand_glow(effects_layer, hand_data, w, h)
                
        # Blend effects with original
        output = cv2.addWeighted(output, 1.0, effects_layer, 0.6, 0)
        
        return output
        
    def _draw_animated_rings(self, layer: np.ndarray, w: int, h: int):
        """Draw animated energy rings."""
        center_x, center_y = w // 2, h // 2
        
        # Update ring angles
        for i in range(len(self.ring_angles)):
            self.ring_angles[i] += 2 + i
            
        # Draw concentric rings
        for i, angle in enumerate(self.ring_angles):
            radius = 100 + i * 60
            
            # Calculate ellipse points
            points = []
            for theta in range(0, 360, 10):
                rad = np.radians(theta + angle)
                x = int(center_x + radius * np.cos(rad))
                y = int(center_y + radius * 0.6 * np.sin(rad))
                points.append((x, y))
                
            # Draw ring segments
            color = interpolate_color(
                ColorPalette.CYAN,
                ColorPalette.BLUE,
                i / len(self.ring_angles)
            )
            
            for j in range(len(points) - 1):
                alpha = abs(np.sin(np.radians(j * 10 + self.frame_count * 2)))
                segment_color = interpolate_color(
                    color,
                    (0, 0, 0),
                    1 - alpha
                )
                cv2.line(layer, points[j], points[j+1], segment_color, 2)
                
    def _update_and_draw_particles(self, layer: np.ndarray, w: int, h: int):
        """Update and draw particle effects."""
        # Spawn new particles
        if len(self.particles) < self.max_particles and self.frame_count % 5 == 0:
            self._spawn_particle(w, h)
            
        # Update and draw existing particles
        particles_to_remove = []
        
        for i, particle in enumerate(self.particles):
            # Update position
            particle['x'] += particle['vx']
            particle['y'] += particle['vy']
            particle['life'] -= particle['decay']
            
            # Check if particle should be removed
            if particle['life'] <= 0:
                particles_to_remove.append(i)
                continue
                
            # Draw particle
            alpha = particle['life']
            size = int(particle['size'] * alpha)
            
            if size > 0:
                color = interpolate_color(
                    particle['color'],
                    (0, 0, 0),
                    1 - alpha
                )
                cv2.circle(layer,
                          (int(particle['x']), int(particle['y'])),
                          size, color, -1)
                          
        # Remove dead particles
        for i in reversed(particles_to_remove):
            self.particles.pop(i)
            
    def _spawn_particle(self, w: int, h: int):
        """Spawn a new particle."""
        particle = {
            'x': np.random.randint(0, w),
            'y': np.random.randint(0, h),
            'vx': np.random.uniform(-1, 1),
            'vy': np.random.uniform(-1, 1),
            'life': 1.0,
            'decay': np.random.uniform(0.01, 0.03),
            'size': np.random.randint(2, 5),
            'color': random.choice([
                ColorPalette.CYAN,
                ColorPalette.BLUE,
                ColorPalette.LIGHT_BLUE
            ])
        }
        self.particles.append(particle)
        
    def _draw_finger_trails(self, layer: np.ndarray, hand_data: Dict):
        """Draw trails following finger tips."""
        h, w = layer.shape[:2]
        
        for hand_idx, landmarks in enumerate(hand_data.get('landmarks', [])):
            # Get index finger tip position
            if len(landmarks) > 8:
                tip_x = int(landmarks[8][0] * w)
                tip_y = int(landmarks[8][1] * h)
                
                # Initialize trail history for this hand
                if hand_idx not in self.trail_history:
                    self.trail_history[hand_idx] = deque(maxlen=self.max_trail_length)
                    
                # Add current position to history
                self.trail_history[hand_idx].append((tip_x, tip_y))
                
                # Draw trail
                trail = list(self.trail_history[hand_idx])
                
                for i in range(len(trail) - 1):
                    # Calculate alpha based on position in trail
                    alpha = (i + 1) / len(trail)
                    
                    # Interpolate color
                    color = interpolate_color(
                        ColorPalette.CYAN,
                        ColorPalette.BLUE,
                        alpha
                    )
                    
                    # Draw line segment
                    thickness = max(1, int(4 * alpha))
                    cv2.line(layer, trail[i], trail[i+1], color, thickness)
                    
                # Draw glow at tip
                if trail:
                    tip = trail[-1]
                    for radius in range(10, 0, -2):
                        alpha = (11 - radius) / 10
                        glow_color = interpolate_color(
                            ColorPalette.CYAN,
                            (0, 0, 0),
                            1 - alpha
                        )
                        cv2.circle(layer, tip, radius, glow_color, 1)
                        
    def _draw_hand_glow(self, layer: np.ndarray, hand_data: Dict, w: int, h: int):
        """Draw glow effect around detected hands."""
        for landmarks in hand_data.get('landmarks', []):
            # Calculate hand center
            if landmarks:
                center_x = int(np.mean([lm[0] for lm in landmarks]) * w)
                center_y = int(np.mean([lm[1] for lm in landmarks]) * h)
                
                # Draw pulsating glow
                pulse = 0.5 + 0.5 * np.sin(self.frame_count * 0.1)
                max_radius = int(80 + 20 * pulse)
                
                for radius in range(max_radius, 0, -5):
                    alpha = (max_radius - radius) / max_radius * 0.3 * pulse
                    
                    # Create gradient color
                    color = interpolate_color(
                        ColorPalette.CYAN,
                        (0, 0, 0),
                        1 - alpha
                    )
                    
                    cv2.circle(layer, (center_x, center_y), radius, color, 1)
                    
    def _draw_neon_glow(self, layer: np.ndarray, points: List[Tuple[int, int]],
                        color: Tuple[int, int, int], thickness: int = 2):
        """
        Draw neon glow effect along points.
        
        Args:
            layer: Image layer
            points: List of points to connect
            color: Glow color
            thickness: Line thickness
        """
        if len(points) < 2:
            return
            
        # Draw main line
        for i in range(len(points) - 1):
            cv2.line(layer, points[i], points[i+1], color, thickness)
            
        # Draw glow layers
        for offset in range(1, 4):
            glow_color = interpolate_color(
                color,
                (0, 0, 0),
                offset * 0.25
            )
            for i in range(len(points) - 1):
                cv2.line(layer, points[i], points[i+1], glow_color, thickness + offset * 2)
                
    def _draw_energy_burst(self, layer: np.ndarray, center: Tuple[int, int],
                           color: Tuple[int, int, int]):
        """
        Draw energy burst effect.
        
        Args:
            layer: Image layer
            center: Burst center position
            color: Burst color
        """
        num_rays = 12
        max_length = 50
        
        for i in range(num_rays):
            angle = (360 / num_rays) * i + self.frame_count * 2
            rad = np.radians(angle)
            
            length = max_length * (0.5 + 0.5 * np.sin(self.frame_count * 0.2 + i))
            
            end_x = int(center[0] + length * np.cos(rad))
            end_y = int(center[1] + length * np.sin(rad))
            
            cv2.line(layer, center, (end_x, end_y), color, 2)
            
    def _draw_holographic_grid(self, layer: np.ndarray, w: int, h: int):
        """Draw holographic grid effect."""
        grid_size = 40
        
        # Vertical lines
        for x in range(0, w, grid_size):
            alpha = 0.3 * (1 + np.sin(x * 0.01 + self.frame_count * 0.05))
            color = interpolate_color(
                ColorPalette.CYAN,
                (0, 0, 0),
                1 - alpha
            )
            cv2.line(layer, (x, 0), (x, h), color, 1)
            
        # Horizontal lines
        for y in range(0, h, grid_size):
            alpha = 0.3 * (1 + np.sin(y * 0.01 + self.frame_count * 0.05))
            color = interpolate_color(
                ColorPalette.CYAN,
                (0, 0, 0),
                1 - alpha
            )
            cv2.line(layer, (0, y), (w, y), color, 1)
            
    def toggle_effect(self, effect_name: str) -> bool:
        """
        Toggle a visual effect on/off.
        
        Args:
            effect_name: Name of the effect to toggle
            
        Returns:
            New state of the effect
        """
        if hasattr(self, f'show_{effect_name}'):
            current = getattr(self, f'show_{effect_name}')
            setattr(self, f'show_{effect_name}', not current)
            new_state = not current
            self.logger.info(f"{effect_name} effect {'enabled' if new_state else 'disabled'}")
            return new_state
        return False
        
    def clear_trails(self):
        """Clear all finger trails."""
        self.trail_history.clear()
        self.logger.info("Trails cleared")


import random


# Test the module if run directly
if __name__ == "__main__":
    print("Testing Jarvis Visuals...")
    
    visuals = JarvisVisuals()
    
    cap = cv2.VideoCapture(0, cv2.CAP_AVFOUNDATION)
    
    while True:
        ret, frame = cap.read()
        if not ret:
            break
            
        frame = cv2.flip(frame, 1)
        
        # Create dummy hand data
        hand_data = {
            'hands_detected': 1,
            'landmarks': [
                [(0.3 + 0.1 * np.sin(i * 0.1), 0.4 + 0.1 * np.cos(i * 0.1), 0) 
                 for i in range(21)]
            ]
        }
        
        # Apply effects
        output = visuals.apply_effects(frame, hand_data)
        
        cv2.imshow("Jarvis Visuals Test", output)
        
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break
            
    cap.release()
    cv2.destroyAllWindows()
