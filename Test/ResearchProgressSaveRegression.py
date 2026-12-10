"""Research persistence, using the shared real wire-format regression fixture."""
import sys
from LegacySaveCompatibilityRegression import run

run(research_only=True, negative='--negative-control' in sys.argv)
