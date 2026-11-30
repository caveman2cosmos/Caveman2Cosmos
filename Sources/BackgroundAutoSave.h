#pragma once

#include "CyArgsList.h"
#include "CvDLLPythonIFaceBase.h"
#include "CvDLLEngineIFaceBase.h"
#include "CvDLLUtilityIFaceBase.h"

namespace BackgroundAutoSave
{
	inline void request(bool initial = false)
	{
		CvDLLPythonIFaceBase* python = gDLL->getPythonIFace();
		long handled = 0;
		CyArgsList args;
		args.add(initial);
		if (python && python->isInitialized()
		&& python->callFunction("CvAppInterface", "backgroundAutoSave", args.makeFunctionArgs(), &handled)
		&& handled)
		{
			return;
		}
		gDLL->getEngineIFace()->AutoSave(initial);
	}
}
