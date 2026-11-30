# Dynamic viewport on master

Ported from `performanceFinal` at `453c79c5d93a9621c74f841354aa958182c08e83`
onto master `208350262`.

The viewport is enabled in `ParallelMaps_GlobalDefines.xml` before maps are
read. Its default size is 40 by 26 plots, clipped to smaller maps. Old BUG
viewport preferences no longer replace these startup dimensions. Loading a
save requests the complete resident viewport before ordinary scrolling paging
takes over.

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

All new test filenames end in `Test`. Native C++ fixtures use `C2C_CLANG23`
with Windows SDK `INCLUDE`/`LIB` configured; the Python UI fixtures require
Python 2.4. These checks do not replace a visual play-test in the running game.
