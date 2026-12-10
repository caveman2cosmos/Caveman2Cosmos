"""Create a small native WorldBuilder fixture; does not launch or modify a game."""
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT/'Build/Peacekeeping/scenario.CivBeyondSwordWBSave'
tree = ET.parse(ROOT/'Assets/XML/Civilizations/CIV4CivilizationInfos.xml').getroot()
for element in tree.iter():
    element.tag = element.tag.split('}')[-1]
civs = {c.findtext('Type'): c for c in tree.iter('CivilizationInfo')}
names = ('GERMANY', 'PERSIA', 'ROME', 'FRANCE', 'ENGLAND')
roles = ('Aggressor', 'Protected', 'Supporter', 'Opponent', 'Abstainer')
xs = (5, 15, 25, 35, 40)
parts = ['''BeginMeta
 Version=C2C_2
 Description=Peacekeeping Missions five-voter regression
 ModPath=Mods\\Caveman2Cosmos
EndMeta
BeginGame
 Era=C2C_ERA_PREHISTORIC
 Speed=GAMESPEED_SNAIL
 Calendar=CALENDAR_DEFAULT
 Option=GAMEOPTION_ENABLE_UNITED_NATIONS
 Option=GAMEOPTION_PEACEKEEPING_MISSIONS
 GameTurn=0
 StartYear=-200000
EndGame
BeginMap
 grid width=44
 grid height=28
 top latitude=90
 bottom latitude=-90
 wrap X=0
 wrap Y=0
 world size=WORLDSIZE_STANDARD
 climate=CLIMATE_TEMPERATE
 sealevel=SEALEVEL_MEDIUM
 Randomize Resources=0
EndMap
''']
for i in range(5):
    parts.append('BeginTeam\n TeamSlot=%d\n Tech=TECH_CAVE_DWELLING\n'%i)
    parts.extend(' ContactWithTeam=%d\n'%j for j in range(5) if j != i)
    parts.append('EndTeam\n')
for i, name in enumerate(names):
    civ = civs['CIVILIZATION_'+name]
    parts.append('''BeginPlayer
 PlayerSlot=%d
 Team=%d
 LeaderType=%s
 CivType=CIVILIZATION_%s
 Color=%s
 ArtStyle=%s
 PlayableCiv=1
 StartingX=%d, StartingY=12
 Handicap=HANDICAP_NOBLE
EndPlayer
'''%(i, i, civ.findtext('Leaders/Leader/LeaderName'), name,
     civ.findtext('DefaultPlayerColor'), civ.findtext('ArtStyleType'), xs[i]))
for x in range(44):
    for y in range(28):
        parts.append('BeginPlot\n x=%d, y=%d\n TerrainType=TERRAIN_GRASSLAND\n PlotType=2\n TeamReveal=0,1,2,3,4,\n'%(x,y))
        if y == 12 and x in xs:
            i = xs.index(x)
            parts.append(''' BeginCity
 CityOwner=%d
 CityName=%s
 CityPopulation=%d
 CityCultures
  Player=|%d| Culture=|10000000|
 !CityCultures
 EndCity
 BeginUnit
 UnitType=UNIT_CLUBMAN, UnitOwner=%d
 Level=1, Experience=0
 UnitAIType=UNITAI_CITY_DEFENSE
 EndUnit
'''%(i, roles[i], 25 if i in (1,2) else 2, i, i))
        parts.append('EndPlot\n')
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(''.join(parts), encoding='utf-8')
print(out)
