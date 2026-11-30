# Dynamic viewport on master

Ported from `performanceFinal` at `453c79c5d93a9621c74f841354aa958182c08e83`
onto master `208350262`.

Dynamic Viewport is enabled by default. BUG Options / General contains its
enable switch, width and height in plots, and separate X/Y terrain preload
distances. Defaults are 40 by 26 plots and four plots of preload per axis.
The viewport is clipped to smaller maps. Smaller dimensions save memory;
larger dimensions allow more terrain around the camera. Preloading prepares
terrain ahead of the camera within the resident viewport.

All five settings require restarting the game. BUG saves preferences when
the options screen closes; the DLL captures them once when BUG initializes.
Loading another save in the same process retains that startup configuration.
Legacy viewport preferences are ignored. Loading a save requests the complete
resident viewport before ordinary scrolling paging takes over.

The port includes both-axis rolling, camera bounds and zoom preservation at
the poles, minimap navigation and camera outline, fogged-water rendering,
interface path-preview topology and refresh, selection/cursor/indicator
retention, and unit/city model lifecycle fixes. Resource and unit indicator
layers remain mutually exclusive across viewport transitions.

The strategy overlay keeps canonical world coordinates while drawing and
picking through the viewport: Ctrl+X toggles visibility, Alt+X edits, and
Shift+X changes the planning radius. The minimap textures are part of the port.

VC71-compatible syntax retains the existing master build configuration. No
Fluid End Turn runtime, AI optimizations, new save format or fog RNG changes
are required. The master map, plot, unit and game readers/writers are unchanged.

## Validation

- Full master `Release-build` with the existing VC71 toolchain.
- 19 native fixtures with Clang 23, including actual x86 scroll thunks and
  executable fingerprints, loading/preload, world boundaries, path preview,
  model lifecycle, layer controls, minimap, selection and indicators.
- Python 2.4 UI fixtures for camera preservation, minimap outline/fog and
  dot-map drawing, picking, persistence and editing.
- Configurable geometry, per-axis preload, camera limits and restart-only
  settings capture are covered by `DynamicViewportOptionsTest.py`.
- In-game Sunlight smoke test (2026-11-30), using a private installation and
  an unchanged input save: defaults 40x26 / preload 4,4; restart to 48x32 /
  2,8; restart with the viewport disabled (full 144x96 map); restart to
  32x24 / 8,2. Each changed size passed 40 camera moves across both axes and
  coordinate round trips. BUG controls saved their values while the active
  configuration remained fixed until restart. Final labels were checked in
  the running BUG screen. No Python errors occurred in these clean runs.

All new test filenames end in `Test`. Native C++ fixtures use `C2C_CLANG23`
with Windows SDK `INCLUDE`/`LIB` configured; the Python UI fixtures require
Python 2.4. The smoke test covers loading and camera movement, not a complete
AI turn or every viewport size and graphics configuration.
