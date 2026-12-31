import sys

# antes que nada, y con sintaxis que un Python viejo entienda: si no, solo vería un error de sintaxis de otro archivo
if sys.version_info < (3, 12):
    sys.stderr.write("memgov needs Python 3.12 or newer, and %s is %d.%d. Install one from python.org or Homebrew and start memgov with it.\n"
                     % ((sys.executable,) + tuple(sys.version_info[:2])))
    # 1 significaría que la capa incumple
    sys.exit(2)

VERSION = "0.7.1"
# versión del formato de los informes: sube cuando un cambio rompe a quien los lee
FORMAT = 2
