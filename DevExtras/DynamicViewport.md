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

Dynamic scrolling is the only gameplay viewport mode. Static camera sectors,
their automatic fallback, full-viewport Alt+numpad jumps, and the experimental
control/synchronous modes have been removed. Each axis rolls independently
on flat, cylindrical, vertically wrapping and toroidal maps, including maps
that fit completely along one axis. Finite axes stop at the world boundary.
Centering on a resident unit, including a unit near the viewport edge, moves
the camera without rebuilding the scene. Initial/loading scenes, distant
jumps, advisor transitions and a locked city view missing its work area still
use a complete scene rebase.

The shared `CvViewport` map interface remains: loading, minimap/selection
jumps and advisor transitions still need coordinate conversion and scene
lifecycle management. A dynamic rebase at a real world edge refreshes the
EXE's camera bounds while preserving the camera; it is not a static scrolling
mode. The scaled transform is retained for the military advisor's map.
Scrolling respects the normal popup/focus/camera-lock guards; the scripted
override has been removed. Frame updates and minimap redraws yield while a
map scene is being rebuilt.

VC71-compatible syntax retains the existing master build configuration. No
Fluid End Turn runtime, AI optimizations, new save format or fog RNG changes
are required. The master map, plot, unit and game readers/writers are unchanged.

## Validation

- Full master `Release-build` with the existing VC71 toolchain.
- 22 native fixtures with Clang 23, including actual x86 scroll thunks and
  executable fingerprints, loading/preload, world boundaries, path preview,
  model lifecycle, layer controls, minimap, selection and indicators.
- Five Python 2.4 UI fixtures for camera preservation, minimap outline/fog and
  dot-map drawing, picking, persistence and editing.
- Configurable geometry, per-axis preload, camera limits and restart-only
  settings capture are covered by `DynamicViewportOptionsTest.py`.
- `DynamicViewportTopologyTest.py` executes production coordinate mappings
  and axis selection on all four wrap combinations, finite boundaries,
  maps fitting one or both axes, and one-plot overlap gaps. It checks retained
  native render slots and over three million coordinate round trips. This
  topology fixture also passed with the production VC71 compiler.
- `DynamicViewportRecenterTest.py` executes production selection dispatch,
  checking resident/edge centering, first load, distant jumps, the advisor and
  locked city views. `MinimapTransitionUITest.py` checks that the native HUD
  is untouched during a scene transition and redraw resumes afterward.
- In-game Sunlight smoke test (2026-11-30), using a private installation and
  an unchanged input save: defaults 40x26 / preload 4,4; restart to 48x32 /
  2,8; restart with the viewport disabled (full 144x96 map); restart to
  32x24 / 8,2. Each changed size passed 40 camera moves across both axes and
  coordinate round trips. BUG controls saved their values while the active
  configuration remained fixed until restart. Final labels were checked in
  the running BUG screen. No Python errors occurred in these clean runs.
- Dynamic-only flat-map test: an 80x64 scenario reached all four boundaries
  (viewport origins X=0..40, Y=0..38), rolled back into the interior, and
  navigated to a corner city through an actual minimap click. Its native save
  was reloaded in a fresh process and passed both-axis scrolling with the
  ordinary UI guards enabled. The final DLL also passed resident/edge unit
  centering, actual minimap navigation and 96 camera moves after reloading
  that save. These runs produced no Python errors.
- Dynamic-only toroidal-map test: an 80x64 scenario crossed both world seams
  during 96 camera moves, returning to its starting camera position without
  Python errors. Sunlight also passed 96 both-axis moves after its startup
  dialogs were dismissed, using the ordinary UI guards and leaving turn 3622
  and the input save unchanged. These scripted moves deliberately advance one
  plot every 0.6 seconds; they are functional checks, not a frame-rate measure.

All new test filenames end in `Test`. Native C++ fixtures use `C2C_CLANG23`
with Windows SDK `INCLUDE`/`LIB` configured; the Python UI fixtures require
Python 2.4. The smoke test covers loading and camera movement, not a complete
AI turn or every viewport size and graphics configuration.
