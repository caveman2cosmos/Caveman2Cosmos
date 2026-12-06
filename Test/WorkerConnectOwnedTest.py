from pathlib import Path
import os, subprocess
ROOT=Path(__file__).resolve().parents[1]
def function(text,signature):
 a=text.index(signature);b=text.index('{',a)+1;depth=1
 while depth:depth+=(text[b]=='{')-(text[b]=='}');b+=1
 return text[a:b]
def compile_and_run(source,name):
 common=Path(subprocess.check_output(['git','rev-parse','--git-common-dir'],cwd=ROOT,text=True).strip())
 if not common.is_absolute():common=ROOT/common
 sdk=common.resolve().parent/'Build/deps/Microsoft Visual C++ Toolkit 2003'
 out=ROOT/'Build'/name;out.mkdir(parents=True,exist_ok=True)
 (out/(name+'.cpp')).write_text(source,encoding='ascii')
 env=dict(os.environ);env['PATH']=str(sdk/'bin')+os.pathsep+env['PATH']
 subprocess.run([str(sdk/'bin/cl.exe'),'/nologo','/O2','/MT','/EHsc','/Zc:forScope',
  '/I'+str(sdk/'include'),'/I'+str(ROOT/'Sources'),'/Fe'+name+'.exe',name+'.cpp',
  '/link','/LIBPATH:'+str(sdk/'lib')],cwd=out,env=env,check=True)
 subprocess.run([str(out/(name+'.exe'))],cwd=out,env=env,check=True)

current=function((ROOT/"Sources/CvUnitAI.cpp").read_text("utf-8-sig"),"bool CvUnitAI::AI_connectBonus(")
original=r'''
bool CvUnitAI::oldConnectBonus(bool bTestTrade)
{
	PROFILE_FUNC();
	const CvMap& map = GC.getMap();
	const CvArea* pArea = area();
	const TeamTypes eTeam = getTeam();
	const PlayerTypes ePlayer = getOwner();

	for (int iI = map.numPlots() - 1; iI > -1; iI--)
	{
		CvPlot* plotX = map.plotByIndex(iI);

		if (plotX->getOwner() == ePlayer
		&& AI_plotValid(plotX)
		&& plotX->area() == pArea
		&& plotX->getNonObsoleteBonusType(eTeam) != NO_BONUS
		&& !plotX->isConnectedToCapital()
		&& (
			!bTestTrade
			|| plotX->getImprovementType() != NO_IMPROVEMENT
			&& GC.getImprovementInfo(plotX->getImprovementType()).isImprovementBonusTrade(plotX->getNonObsoleteBonusType(eTeam))
			)
		&& AI_connectPlot(plotX))
		{
			return true;
		}
	}
	return false;
}'''
template=Path(__file__).with_name("WorkerConnectOwnedFixtureTest.cpp").read_text()
compile_and_run(template.replace("// EXTRACTED_CONNECTION_FUNCTIONS",current+"\n"+original),"WorkerConnectOwnedTest")
