//  $Header:
//------------------------------------------------------------------------------------------------
//
//  FILE:    CvPropertySolver.cpp
//
//  PURPOSE: Singleton class for solving the system of property manipulators
//
//------------------------------------------------------------------------------------------------

#include "CvGameCoreDLL.h"
#include "CvPropertyManipulators.h"
#include "FProfiler.h"
#include "CvGameAI.h"
#include "CvGlobals.h"
#include "CvInfos.h"

PropertySourceContext::PropertySourceContext(CvPropertySource* pSource, const CvGameObject* pObject) : m_pSource(pSource), m_pObject(pObject), m_iData1(0), m_iData2(0)
{
	m_iCurrentAmount = pObject->getPropertiesConst()->getValueByProperty(pSource->getProperty());
}

CvPropertySource* PropertySourceContext::getSource() const
{
	return m_pSource;
}

const CvGameObject* PropertySourceContext::getObject() const
{
	return m_pObject;
}

int PropertySourceContext::getData1() const
{
	return m_iData1;
}

int PropertySourceContext::getData2() const
{
	return m_iData2;
}

void PropertySourceContext::setData1(int iData)
{
	m_iData1 = iData;
}

void PropertySourceContext::setData2(int iData)
{
	m_iData2 = iData;
}

void PropertySourceContext::doPredict(CvPropertySolver* pSolver)
{
	const int iChange = m_pSource->getSourcePredict(m_pObject, m_iCurrentAmount, this);
	pSolver->addChange(m_pObject, m_pSource->getProperty(), iChange);
}

void PropertySourceContext::doCorrect(CvPropertySolver* pSolver)
{
	const PropertyTypes eProperty = m_pSource->getProperty();
	const int iPredicted = pSolver->getPredictValue(m_pObject, eProperty);
	const int iChange = m_pSource->getSourceCorrect(m_pObject, m_iCurrentAmount, iPredicted, this);
	pSolver->addChange(m_pObject, eProperty, iChange);
}


PropertyInteractionContext::PropertyInteractionContext(CvPropertyInteraction* pInteraction, const CvGameObject* pObject) : m_pInteraction(pInteraction), m_pObject(pObject)
{
	m_iCurrentAmountSource = pObject->getPropertiesConst()->getValueByProperty(pInteraction->getSourceProperty());
	m_iCurrentAmountTarget = pObject->getPropertiesConst()->getValueByProperty(pInteraction->getTargetProperty());
}

CvPropertyInteraction* PropertyInteractionContext::getInteraction() const
{
	return m_pInteraction;
}

const CvGameObject* PropertyInteractionContext::getObject() const
{
	return m_pObject;
}

void PropertyInteractionContext::doPredict(CvPropertySolver* pSolver)
{
	const std::pair<int,int> iChange = m_pInteraction->getPredict(m_iCurrentAmountSource, m_iCurrentAmountTarget);
	pSolver->addChange(m_pObject, m_pInteraction->getSourceProperty(), iChange.first);
	pSolver->addChange(m_pObject, m_pInteraction->getTargetProperty(), iChange.second);
}

void PropertyInteractionContext::doCorrect(CvPropertySolver* pSolver)
{
	const PropertyTypes ePropertySource = m_pInteraction->getSourceProperty();
	const PropertyTypes ePropertyTarget = m_pInteraction->getTargetProperty();
	const int iPredictedAmountSource = pSolver->getPredictValue(m_pObject, ePropertySource);
	const int iPredictedAmountTarget = pSolver->getPredictValue(m_pObject, ePropertyTarget);
	const std::pair<int,int> iChange = m_pInteraction->getCorrect(m_iCurrentAmountSource, m_iCurrentAmountTarget, iPredictedAmountSource, iPredictedAmountTarget);
	pSolver->addChange(m_pObject, ePropertySource, iChange.first);
	pSolver->addChange(m_pObject, ePropertyTarget, iChange.second);
}


void PropertyPropagatorContext::doPredict(CvPropertySolver* pSolver, const PropertyPropagatorTargets& targets, std::vector<int>& amounts) const
{
	PROFILE_EXTRA_FUNC();
	amounts.resize(targetCount);
	for (size_t i = 0; i < targetCount; ++i)
	{
		amounts[i] = targets[firstTarget + i].amount;
	}
	std::vector<int>& aiPredict = pSolver->getCache1();
	aiPredict.resize(targetCount);
	propagator->getPredict(amounts, aiPredict);

	const PropertyTypes eProperty = propagator->getProperty();
	for (size_t i = 0; i < targetCount; ++i)
	{
		pSolver->addChange(targets[firstTarget + i].object, eProperty, aiPredict[i]);
	}
}

void PropertyPropagatorContext::doCorrect(CvPropertySolver* pSolver, const PropertyPropagatorTargets& targets, std::vector<int>& amounts) const
{
	PROFILE_EXTRA_FUNC();
	const PropertyTypes eProperty = propagator->getProperty();
	std::vector<int>& aiPredict = pSolver->getCache1();
	// Scratch belongs to this context only: the previous prediction/correction
	// must not remain at the front and be mistaken for these target values.
	aiPredict.resize(targetCount);
	amounts.resize(targetCount);
	for (size_t i = 0; i < targetCount; ++i)
	{
		const PropertyPropagatorTarget& target = targets[firstTarget + i];
		amounts[i] = target.amount;
		aiPredict[i] = pSolver->getPredictValue(target.object, eProperty);
	}
	std::vector<int>& aiCorrect = pSolver->getCache2();
	aiCorrect.resize(targetCount);
	propagator->getCorrect(amounts, aiPredict, aiCorrect);
	for (size_t i = 0; i < targetCount; ++i)
	{
		pSolver->addChange(targets[firstTarget + i].object, eProperty, aiCorrect[i]);
	}
}


void PropertySolverMap::addChange(const CvGameObject* pObject, PropertyTypes eProperty, int iChange)
{
	m_mapPropertyChanges[pObject].changeValueByProperty(eProperty, iChange);
}

int PropertySolverMap::getPredictValue(const CvGameObject* pObject, PropertyTypes eProperty)
{
	return m_mapProperties[pObject].getValueByProperty(eProperty);
}

void PropertySolverMap::computePredictValues()
{
	PROFILE_EXTRA_FUNC();
	for (PropertySolverMapType::iterator it = m_mapPropertyChanges.begin(); it != m_mapPropertyChanges.end(); ++it)
	{
		const CvGameObject* pObject = it->first;
		PropertySolverMapType::iterator it2 = m_mapProperties.find(pObject);
		if (it2 == m_mapProperties.end())
		{
			const CvProperties* pObjProp = pObject->getProperties();
			it2 = m_mapProperties.insert(std::make_pair(pObject, CvProperties())).first;
			it2->second.addProperties(pObjProp);
		}
		it2->second.addProperties(&(it->second));
	}
	m_mapPropertyChanges.clear();
}


void PropertySolverMap::applyChanges()
{
	PROFILE_EXTRA_FUNC();
	for(PropertySolverMapType::iterator it = m_mapPropertyChanges.begin(); it != m_mapPropertyChanges.end(); ++it)
	{
		CvProperties* pProp = it->first->getProperties();
		pProp->addProperties(&(it->second));
	}
	m_mapPropertyChanges.clear();

	// Changes are applied, clear the intermediate values
	m_mapProperties.clear();
}



void CvPropertySolver::instantiateSource(const CvGameObject* pObject, CvPropertySource* pSource)
{
	if (pSource->isActive(pObject))
	{
		m_aSourceContexts.push_back(PropertySourceContext(pSource, pObject));
	}
}

void callInstantiateSource(const CvGameObject* pObject, CvPropertySource* pSource, CvPropertySolver* pSolver)
{
	pSolver->instantiateSource(pObject, pSource);
}

void CvPropertySolver::instantiateInteraction(const CvGameObject* pObject, CvPropertyInteraction* pInteraction)
{
	if (pInteraction->isActive(pObject))
	{
		m_aInteractionContexts.push_back(PropertyInteractionContext(pInteraction, pObject));
	}
}

void callInstantiateInteraction(const CvGameObject* pObject, CvPropertyInteraction* pInteraction, CvPropertySolver* pSolver)
{
	pSolver->instantiateInteraction(pObject, pInteraction);
}

void CvPropertySolver::instantiatePropagator(const CvGameObject* pObject, CvPropertyPropagator* pPropagator)
{
	if (pPropagator->isActive(pObject))
	{
		m_apPropagatorTargetScratch.clear();
		pPropagator->getTargetObjects(pObject, m_apPropagatorTargetScratch);
		const PropertyPropagatorContext context = { pPropagator, m_aPropagatorTargets.size(), m_apPropagatorTargetScratch.size() };
		const PropertyTypes eProperty = pPropagator->getProperty();
		foreach_(const CvGameObject* object, m_apPropagatorTargetScratch)
		{
			const PropertyPropagatorTarget target = { object, object->getPropertiesConst()->getValueByProperty(eProperty) };
			m_aPropagatorTargets.append(target);
		}
		m_aPropagatorContexts.append(context);
	}
}

void callInstantiatePropagator(const CvGameObject* pObject, CvPropertyPropagator* pPropagator, CvPropertySolver* pSolver)
{
	pSolver->instantiatePropagator(pObject, pPropagator);
}

void CvPropertySolver::instantiateManipulators(const CvGameObject* pObject, const CvPropertyManipulators* pMani)
{
	PROFILE_EXTRA_FUNC();
	// Sources
	foreach_(CvPropertySource* pSource, pMani->getSources())
	{
		const RelationTypes eRelation = pSource->getRelation();
		if (eRelation == NO_RELATION)
		{
			instantiateSource(pObject, pSource);
		}
		else
		{
			pObject->foreachRelated(pSource->getObjectType(), eRelation, bind(callInstantiateSource, _1, pSource, this), pSource->getRelationData());
		}
	}
	// Interactions
	foreach_(CvPropertyInteraction* pInteraction, pMani->getInteractions())
	{
		const RelationTypes eRelation = pInteraction->getRelation();
		if (eRelation == NO_RELATION)
		{
			instantiateInteraction(pObject, pInteraction);
		}
		else
		{
			pObject->foreachRelated(pInteraction->getObjectType(), eRelation, bind(callInstantiateInteraction, _1, pInteraction, this), pInteraction->getRelationData());
		}
	}
	// Propagators
	foreach_(CvPropertyPropagator* pPropagator, pMani->getPropagators())
	{
		const RelationTypes eRelation = pPropagator->getRelation();
		if (eRelation == NO_RELATION)
		{
			instantiatePropagator(pObject, pPropagator);
		}
		else
		{
			pObject->foreachRelated(pPropagator->getObjectType(), eRelation, bind(callInstantiatePropagator, _1, pPropagator, this), pPropagator->getRelationData());
		}
	}
}

void CvPropertySolver::instantiateGlobalManipulators(const CvGameObject *pObject)
{
	PROFILE_EXTRA_FUNC();
	foreach_(const CvPropertyManipulators* pMani, m_apGlobalManipulators)
	{
		instantiateManipulators(pObject, pMani);
	}
}

// helper functions
void callInstantiateManipulators(const CvGameObject* pObject, const CvPropertyManipulators* pMani, CvPropertySolver* pSolver)
{
	pSolver->instantiateManipulators(pObject, pMani);
}

void callInstantiateGlobalManipulators(const CvGameObject* pObject, CvPropertySolver* pSolver)
{
	PROFILE_EXTRA_FUNC();
	pSolver->instantiateGlobalManipulators(pObject);
	pObject->foreachManipulator(bind(callInstantiateManipulators, pObject, _1, pSolver));
}

void CvPropertySolver::gatherActiveManipulators()
{
	PROFILE_EXTRA_FUNC();
	for (int i=0; i<NUM_GAMEOBJECTS; i++)
	{
		GC.getGame().getGameObject()->foreach((GameObjectTypes)i, bind(callInstantiateGlobalManipulators, _1, this));
	}
}

void CvPropertySolver::predictSources()
{
	PROFILE_EXTRA_FUNC();
	foreach_(PropertySourceContext& context, m_aSourceContexts)
	{
		context.doPredict(this);
	}
}

void CvPropertySolver::correctSources()
{
	PROFILE_EXTRA_FUNC();
	foreach_(PropertySourceContext& context, m_aSourceContexts)
	{
		context.doCorrect(this);
	}
}

void CvPropertySolver::predictInteractions()
{
	PROFILE_EXTRA_FUNC();
	foreach_(PropertyInteractionContext& context, m_aInteractionContexts)
	{
		context.doPredict(this);
	}
}

void CvPropertySolver::correctInteractions()
{
	PROFILE_EXTRA_FUNC();
	foreach_(PropertyInteractionContext& context, m_aInteractionContexts)
	{
		context.doCorrect(this);
	}
}

void CvPropertySolver::predictPropagators()
{
	PROFILE_EXTRA_FUNC();
	for (size_t i = 0; i < m_aPropagatorContexts.size(); ++i)
	{
		m_aPropagatorContexts[i].doPredict(this, m_aPropagatorTargets, m_aiPropagatorAmountScratch);
	}
}

void CvPropertySolver::correctPropagators()
{
	PROFILE_EXTRA_FUNC();
	for (size_t i = 0; i < m_aPropagatorContexts.size(); ++i)
	{
		m_aPropagatorContexts[i].doCorrect(this, m_aPropagatorTargets, m_aiPropagatorAmountScratch);
	}
}


void callResetPropertyChange(const CvGameObject* pObject)
{
	pObject->getProperties()->clearChange();
}

std::vector<int>& CvPropertySolver::getCache1()
{
	return m_aiCache1;
}

std::vector<int>& CvPropertySolver::getCache2()
{
	return m_aiCache2;
}

int CvPropertySolver::getPredictValue(const CvGameObject *pObject, PropertyTypes eProperty)
{
	return m_mapProperties.getPredictValue(pObject, eProperty);
}

void CvPropertySolver::addChange(const CvGameObject* pObject, PropertyTypes eProperty, int iChange)
{
	m_mapProperties.addChange(pObject, eProperty, iChange);
}

void CvPropertySolver::resetPropertyChanges()
{
	PROFILE_EXTRA_FUNC();
	for (int i=0; i<NUM_GAMEOBJECTS; i++)
	{
		GC.getGame().getGameObject()->foreach((GameObjectTypes)i, callResetPropertyChange);
	}
}

void CvPropertySolver::gatherGlobalManipulators()
{
	PROFILE_EXTRA_FUNC();
	// Global manipulators first
	for (int i=0; i<GC.getNumPropertyInfos(); i++)
	{
		m_apGlobalManipulators.push_back(GC.getPropertyInfo((PropertyTypes)i).getPropertyManipulators());
	}
}

void CvPropertySolver::gatherAndSolve()
{
	gatherActiveManipulators();

	// Propagators first
	predictPropagators();
	m_mapProperties.computePredictValues();
	correctPropagators();
	m_aPropagatorContexts.clear();
	m_aPropagatorTargets.clear();
	m_apPropagatorTargetScratch.clear();
	m_mapProperties.applyChanges();

	// Interactions next
	predictInteractions();
	m_mapProperties.computePredictValues();
	correctInteractions();
	m_mapProperties.applyChanges();
	m_aInteractionContexts.clear();

	// Sources last
	predictSources();
	m_mapProperties.computePredictValues();
	correctSources();
	m_mapProperties.applyChanges();
	m_aSourceContexts.clear();
}


void CvPropertySolver::doTurn()
{
	PROFILE_FUNC();

	resetPropertyChanges();

	gatherGlobalManipulators();

	gatherAndSolve();

	m_apGlobalManipulators.clear();
}

