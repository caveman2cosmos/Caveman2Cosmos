#pragma once

class CvCity;
class CvPlot;
class CvUnit;
class CvViewport;

namespace AdaptiveMapRendering
{
	// Captured once at BUG startup, after resolving the viewport settings.
	extern bool enabled;
	extern const void* borderReader;
	void updateFrame();
	void reset(const CvViewport* view = NULL);

	bool outside(const CvPlot& plot);
	bool outsideCity(const CvCity& city);
	bool billboardOnly();
	bool outsideModels(const CvPlot& plot);
	bool outsideUnitModels(const CvPlot& plot);
	bool canLoadUnit(const CvUnit* unit);
	void deferUnitRelease(const CvUnit& unit);
	void clearSavedModels();
}
