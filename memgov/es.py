"""Traducción al español de cada mensaje. La clave es el texto en inglés tal como está en el código, con sus mismos huecos."""

ES = {
    # valores de los informes
    "passes": "cumple", "breaks": "incumple", "improvable": "mejorable", "not implemented": "no implementado", "inconclusive": "sin concluir",
    "measured": "medido", "not measured": "no medido", "error": "error",
    "coincides": "coincide", "does not coincide": "no coincide",
    "releases": "suelta", "barely releases": "casi no suelta",
    "uses less": "usa menos", "no effect": "sin efecto", "did not ask": "no preguntó", "not applied": "no aplicado",
    "ok": "ok", "warning": "aviso", "missing": "falta",
    "Wine": "Wine", "graphics": "gráfica",

    # __main__
    "says whether this Mac is ready to measure, and what is missing": "dice si este Mac está listo para medir y qué falta",
    "examines a layer without any game; with --baseline, tells whether it got worse": "examina una capa sin ningún juego y, con --baseline, avisa si empeoró",
    "measures a game: stutters, swap, peak memory and graphics memory": "mide un juego: tirones, swap, memoria máxima y memoria gráfica",
    "compares reports of a game without and with a memory limit": "compara informes de un juego sin límite y con límite de memoria",
    "says whether a game releases memory while it is played": "dice si un juego suelta memoria mientras se juega",
    "plays a route by itself and compares (needs sidescreen)": "juega solo un recorrido y compara (necesita sidescreen)",
    "lets an AI agent use all of this (it is the agent who starts it)": "deja que un agente de IA use todo esto (lo arranca él)",
    "Lets an AI agent use memgov: a local MCP server. The agent starts it, not you; see docs/guides/use-from-an-agent.md.":
        "Deja que un agente de IA use memgov: un servidor MCP local. Lo arranca el agente, no tú; mira docs/guides/use-from-an-agent.md.",
    "usage: memgov COMMAND [options]": "uso: memgov ORDEN [opciones]",
    '"memgov COMMAND --help" explains each one.': "«memgov ORDEN --help» explica cada una.",
    "interrupted": "interrumpido",

    # opciones comunes
    "card of the layer (layers/*.json)": "ficha de la capa (layers/*.json)",
    "folder where it is installed": "carpeta donde está instalada",
    "folder where it is installed; not needed with --launch": "carpeta donde está instalada; no hace falta con --launch",
    "folder of the report": "carpeta del informe",
    "one of --root and --launch is needed, not both": "hace falta --root o --launch, uno de los dos",
    "{option} goes from {low} to {high}": "{option} va de {low} a {high}",
    "cannot run {path}": "no se puede ejecutar {path}",
    "report: {path}": "informe: {path}",

    # auto
    "Plays a route by itself, without and with a limit in turns, and compares the memory of both.":
        "Juega solo un recorrido, sin límite y con límite por turnos, y compara la memoria de las dos formas.",
    "it only went round the route {n} times": "solo dio {n} vueltas al recorrido",
    "the picture stood still in {still} of {n} rounds": "la imagen estuvo parada en {still} de {n} vueltas",
    "screenshots and reports: {folder}": "capturas e informes: {folder}",
    "the route is not JSON: {why}": "el recorrido no es JSON: {why}",
    "a route only has note, size, focus, start and loop": "el recorrido solo lleva note, size, focus, start y loop",
    "size is written like 1280x720": "size es como 1280x720",
    "focus is two fractions of the window, from 0 to 1": "focus son dos fracciones de la ventana, de 0 a 1",
    "start and loop are lists, and loop has at least one step": "start y loop son listas, y loop lleva algún paso",
    "loop must last something: a key or a wait": "loop tiene que durar algo: una tecla o una espera",
    "invalid step: {step}": "paso no válido: {step}",
    "the game never opened": "el juego no llegó a abrirse",
    "this text never appeared: {text}": "no apareció este texto: {text}",
    "the observer left no report (see observe.log)": "el observador no dejó informe (ver observe.log)",
    "the observer (process {pid}) does not close: the series stops here. Close the game and look at {folder}":
        "el observador (proceso {pid}) no se cierra: se para la serie. Cierra el juego y mira {folder}",
    "command that opens the game another way, such as Steam": "orden que abre el juego por otro camino, p. ej. Steam",
    "route of the game (routes/*.json)": "recorrido del juego (routes/*.json)",
    "sessions of each side, 1 to 10": "partidas de cada lado, 1 a 10",
    "seconds per session, loading included": "segundos por partida, con la carga incluida",
    "leave the window on your own screen: needed while the Mac is locked, when macOS does not let windows be moved":
        "deja la ventana en tu pantalla: hace falta con el Mac bloqueado, cuando macOS no deja mover ventanas",
    "command that leaves everything the same before each session, such as restoring the saved games":
        "orden que deja todo igual antes de cada partida, p. ej. reponer las partidas guardadas",
    "sidescreen is not in the PATH: it presses the keys and looks at the screen":
        "falta sidescreen en el PATH: es quien pulsa las teclas y mira la pantalla",
    "Session {i} of {n}": "Partida {i} de {n}",
    "the game believes there are {mb} MB": "el juego cree que hay {mb} MB",
    "no limit": "sin límite",
    "discarded: {why}": "descartada: {why}",
    "valid: {mb} MB": "válida: {mb} MB",
    "inconclusive: one side has no valid session": "sin concluir: falta una partida válida de algún lado",
    "interrupted: game closed, no comparison": "interrumpido: juego cerrado, sin comparación",

    "the report is cut": "el informe está a medias",
    "the game closed before the time was up": "el juego se cerró antes de que acabara el tiempo",

    # compare
    "Compares reports of the same game without and with a limit, or between two versions/layers (--before and --after).":
        "Compara informes del mismo juego sin límite y con límite, o entre dos versiones o capas (--before y --after).",
    "the game heeds the limit": "el juego hace caso al límite",
    "it saw the limit and its use did not change": "vio el límite y su consumo no cambió",
    "it never asked about memory, or the limit was not below the real one": "no consultó la memoria, o el límite no era menor que el real",
    "the layer does not let that answer be changed": "la capa no deja cambiar esa respuesta",
    "at least one report of each side is needed": "hace falta al menos un informe de cada lado",
    "a report lacks the expected fields": "un informe no tiene los campos esperados",
    "a report was made by another version of memgov: measure again": "un informe lo hizo otra versión de memgov: vuelve a medir",
    "a report was not measured to the end": "un informe no llegó a medirse entero",
    "the reports differ in {field}": "los informes difieren en {field}",
    "a base report was measured with a limit": "un informe base se midió con límite",
    "the limited reports must use a limit, and the same one": "los informes con límite deben usar uno, y el mismo",
    "reports without a limit": "informes sin límite",
    "reports with --limit-mb": "informes con --limit-mb",
    "limit of {mb} MB: {verdict} ({meaning})": "límite de {mb} MB: {verdict} ({meaning})",
    "only a hint, repeat it": "orientativo, falta repetir",
    "peak memory: {before} → {after} MB ({change:+.1f} %)": "memoria máxima: {before} → {after} MB ({change:+.1f} %)",
    "stutters: {before} → {after}": "tirones: {before} → {after}",

    # doctor
    "Says whether this Mac is ready to measure and, if not, what is missing.": "Dice si este Mac está listo para medir y, si no, qué falta.",
    "Mac with Apple Silicon": "Mac con Apple Silicon",
    "on an x86_64 Python or another computer the measurements are worthless": "en un Python x86_64 o en otro equipo las medidas no valen",
    "build/{name} (for {use})": "build/{name} (para {use})",
    "use the zip of a release, which brings it, or compile with make CXX=<clang++ of llvm-mingw>":
        "usa el zip de una versión, que ya lo trae, o compila con make CXX=<clang++ de llvm-mingw>",
    "memory of the Mac without warnings": "memoria del Mac sin aviso",
    "close programs: with little free memory the result is worthless": "cierra programas: con poca memoria libre el resultado no vale",
    "at least {gb} GB free on the disk": "al menos {gb} GB libres en el disco",
    "free some space": "libera espacio",
    "WINEPREFIX of its own": "WINEPREFIX propio",
    "without it your usual Wine is used: export WINEPREFIX=$(mktemp -d)": "sin él se usa tu Wine de siempre: export WINEPREFIX=$(mktemp -d)",
    "WINEPREFIX already created": "WINEPREFIX ya creado",
    "the first probe will take longer and may be cut off: create it first with wineboot":
        "la primera prueba tardará más y puede cortarse: créalo antes con wineboot",
    "card of the layer": "ficha de la capa",
    "card of the layer ({id})": "ficha de la capa ({id})",
    "program that opens the layer": "programa que abre la capa",
    "cannot run {path}: check --root and launch": "no se puede ejecutar {path}: revisa --root y launch",
    "the layer opens a program": "la capa abre un programa",
    "no answer in {s} s: close leftovers with wineserver -k and create another WINEPREFIX":
        "no respondió en {s} s: cierra restos con wineserver -k y crea otro WINEPREFIX",
    "--target and --root go together": "--target y --root van juntos",
    "not ready to measure yet": "no se puede medir todavía",
    "ready to measure": "listo para medir",
    "with --target and --root the layer is checked too": "con --target y --root se revisa también la capa",

    # exam
    "Examines a layer: does it give back the memory a game releases, and does it tell the truth about its content?":
        "Examina una capa: ¿devuelve la memoria que un juego suelta y dice la verdad sobre su contenido?",
    "Ordinary memory the game no longer needs": "Memoria normal que el juego ya no necesita",
    "Textures the game lends (DX11)": "Texturas que el juego presta (DX11)",
    "Data the game lends (DX11)": "Datos que el juego presta (DX11)",
    "Destroyed textures (DX11)": "Texturas destruidas (DX11)",
    "Destroyed textures (DX12)": "Texturas destruidas (DX12)",
    "Change of level: release and load in a row (DX11)": "Cambio de nivel: soltar y cargar seguido (DX11)",
    "Change of level: release and load in a row (DX12)": "Cambio de nivel: soltar y cargar seguido (DX12)",
    "Textures the game sets aside (DX12)": "Texturas apartadas por el juego (DX12)",
    "How much memory it tells the game there is": "Cuánta memoria le dice al juego que hay",
    "it was interrupted": "se interrumpió",
    "it was cut off after {s} s without progress": "se cortó tras {s} s sin avanzar",
    "the probe closed by itself": "la prueba se cerró sola",
    "invalid message: {why}": "mensaje no válido: {why}",
    "repeated message: {step}": "mensaje repetido: {step}",
    "it answers {version}": "responde {version}",
    "only a hint, fewer than 3 repetitions": "orientativo, menos de 3 repeticiones",
    "answered by: {part}": "responde: {part}",
    "repeat: {command}": "repetir: {command}",
    "not tested": "no se probó",
    "CHANGES": "CAMBIA",
    "warning: {note}": "aviso: {note}",
    "the baseline is of another layer ({layer}); to compare two layers use --compare":
        "la referencia es de otra capa ({layer}); para comparar dos capas usa --compare",
    "the baseline has none of these probes": "la referencia no trae ninguna de estas pruebas",
    "compares two reports instead of examining": "compara dos informes en vez de examinar",
    "only this probe; it can be repeated": "solo esta prueba; se puede repetir",
    "1 to 50": "1 a 50",
    "16 to 512, in steps of 16": "16 a 512, de 16 en 16",
    "seconds the layer may go without progress, 5 to 600": "segundos que puede pasar la capa sin avanzar, 5 a 600",
    "to repeat the same content": "para repetir el mismo contenido",
    "earlier report of this same Mac: it fails only if something got worse since":
        "informe anterior en este mismo Mac: solo falla si algo empeora respecto a él",
    "--target and --root are needed": "hacen falta --target y --root",
    "--size-mb goes from 16 to 512, in steps of 16": "--size-mb va de 16 a 512, de 16 en 16",
    "build/{name} is missing: use the zip of a release, which brings it, or compile it with make":
        "falta build/{name}: usa el zip de una versión, que ya lo trae, o compila con make",
    "kind of program: i386 examines the 32-bit part of the layer, and aarch64 the ARM64 one": "tipo de programa: i386 examina la parte de 32 bits de la capa, y aarch64 la de ARM64",
    "highest instant: {peak}   in use by the GPU at once, at most: {wired}   decompressed in RAM (whole Mac): {done}":
        "instante más alto: {peak}   en uso por la gráfica a la vez, como mucho: {wired}   descomprimido en RAM (todo el Mac): {done}",
    "the card does not say that layer runs {arch} programs": "la ficha no dice que esa capa abra programas {arch}",
    "the card says that layer has no DX12": "la ficha dice que esa capa no trae DX12",
    "{n} probes × {runs}, seed {seed}": "{n} pruebas × {runs}, semilla {seed}",
    "against the baseline:": "frente a la referencia:",
    "WORSE: {probes}": "EMPEORA: {probes}",
    "inconclusive: {probes}": "sin concluir: {probes}",
    "nothing got worse": "nada empeoró",

    # observe
    "Opens a game with the wrapper next to it and says whether its stutters coincide with reads from swap.":
        "Lanza un juego con el wrapper al lado y dice si sus tirones coinciden con lecturas del swap.",
    "too few frames": "muy pocos fotogramas",
    "cut off by the time limit": "cortado por tiempo",
    "frames: {n}   usual: {time}": "fotogramas: {n}   normal: {time}",
    "stutters: {n}": "tirones: {n}",
    "times it asked for the limit: {n}": "consultas del límite: {n}",
    "no picture in the last {s} s it was open: frozen, loading, minimized or closing": "sin imagen en los últimos {s} s que estuvo abierto: colgado, cargando, minimizado o cerrándose",
    "graphics memory of the game: not measured": "memoria gráfica del juego: no medida",
    "graphics memory of the game: created {made_mb} MB in {made} pieces, destroyed {destroyed_mb} MB in {destroyed}; at once, {live_peak_mb} MB at most":
        "memoria gráfica del juego: creó {made_mb} MB en {made} piezas, destruyó {destroyed_mb} MB en {destroyed}; a la vez, {live_peak_mb} MB como mucho",
    "{n} of unknown size": "{n} sin tamaño conocido",
    "lent: {offered}   asked back: {reclaimed}   set aside: {evicted}   brought back: {made_resident}":
        "prestó: {offered}   recuperó: {reclaimed}   apartó: {evicted}   trajo de vuelta: {made_resident}",
    "simulated limit: {mb} MB, but the layer did not let it be applied": "límite simulado: {mb} MB, pero la capa no dejó aplicarlo",
    "simulated limit: {mb} MB, seen by the game {n} times": "límite simulado: {mb} MB, visto por el juego {n} veces",
    "peak memory: {peak}   pages read back from swap (whole Mac): {pages}": "memoria máxima: {peak}   páginas traídas del swap (todo el Mac): {pages}",
    '"Coincides" does not prove that swap is the cause.': "«Coincide» no prueba que el swap sea la causa.",
    "command that opens the game another way, such as Steam; memgov only waits and measures":
        "orden que abre el juego por otro camino, p. ej. Steam; memgov solo espera y mide",
    "5 to 7200 seconds": "5 a 7200 segundos",
    "the game believes there is this much video memory: 256 to 65536": "el juego cree que hay esta memoria de vídeo: 256 a 65536",
    "with --launch, the arguments of the game are set in the other program": "con --launch, los argumentos del juego se ponen en el otro programa",
    "{path} does not exist": "no existe {path}",
    "the game already has {name}; it is left alone": "el juego ya trae {name}; no se toca",

    # profile
    "the card is not JSON: {why}": "la ficha no es JSON: {why}",
    "the card is not an object": "la ficha no es un objeto",
    "unknown field: {field}": "campo desconocido: {field}",
    "missing field: {field}": "falta el campo {field}",
    "invalid value in {field}": "valor inválido en {field}",
    "launch must carry {{exe}} as an argument of its own": "launch debe llevar {{exe}} como argumento propio",

    # release
    "Says whether a game releases graphics memory while it is played, leaving loading out, from reports of memgov observe.":
        "Dice si un juego suelta memoria gráfica mientras se juega, sin contar la carga, a partir de informes del observador.",
    "the memory counts over time are not valid": "la cuenta por tramos no es válida",
    "the memory counts over time go back": "la cuenta por tramos retrocede",
    "not a report of memgov observe": "no es un informe del observador",
    "the report was made by another version of memgov: measure again": "el informe lo hizo otra versión de memgov: vuelve a medir",
    "the report was not measured": "el informe no llegó a medirse",
    "the layer did not let the memory be counted": "la capa no dejó contar la memoria",
    "the report has no memory counts": "el informe no trae la cuenta de memoria",
    "{n} pieces of unknown size": "{n} piezas sin tamaño conocido",
    "there are not two readings after loading": "no hay dos lecturas después de la carga",
    "the game had no graphics memory": "el juego no tenía memoria gráfica",
    "second when loading ends": "segundo en que termina la carga",
    "in {seconds} s it destroyed {destroyed_mb} MB; it held {live_mb} MB at once ({percent:.0f} %)":
        "en {seconds} s destruyó {destroyed_mb} MB; tenía {live_mb} MB a la vez ({percent:.0f} %)",
    "no answer: {why}": "sin respuesta: {why}",
    "at some point it lent or set aside pieces": "en algún momento prestó o apartó piezas",

    # trace
    "the wrapper was never loaded": "el wrapper no llegó a cargarse",
    "the last line is cut": "la última línea está cortada",
    "line 1: no valid start": "línea 1: falta un inicio válido",
    "line {n}: not JSON": "línea {n}: no es JSON",
    "line {n}: unknown message or version": "línea {n}: mensaje o versión desconocidos",
    "line {n}: fields are missing or have another type": "línea {n}: faltan campos o tienen otro tipo",
    "line {n}: invalid memory counts": "línea {n}: cuentas de memoria inválidas",
    "line {n}: the memory counts do not add up": "línea {n}: las cuentas de memoria no cuadran",
    "line {n}: message out of place": "línea {n}: mensaje fuera de lugar",
    "line {n}: the wrapper lost {lost} frames": "línea {n}: el wrapper perdió {lost} fotogramas",
    "line {n}: invalid frame time": "línea {n}: tiempo de fotograma inválido",

    # verdict
    "message of another version or another probe": "mensaje de otra versión u otra prueba",
    "message with unexpected fields": "mensaje con campos inesperados",
    "the layer does not offer what the probe asks for ({what}, {hr:#x})": "la capa no ofrece lo que pide la prueba ({what}, {hr:#x})",
    "the probe failed in {what} ({hr:#x})": "la prueba falló en {what} ({hr:#x})",
    "the probe never reached the step {step}": "la prueba no llegó al paso {step}",
    "it answers {hr:#x}": "responde {hr:#x}",
    "Small things made and let go hundreds of times (DX11)": "Cosas pequeñas creadas y soltadas cientos de veces (DX11)",
    "Small things made and let go hundreds of times (DX12)": "Cosas pequeñas creadas y soltadas cientos de veces (DX12)",
    "Different shaders made and let go (DX11)": "Sombreadores distintos creados y soltados (DX11)",
    "Different shaders made and let go (DX12)": "Sombreadores distintos creados y soltados (DX12)",
    "Long command lists recorded and let go (DX12)": "Listas de órdenes largas, grabadas y soltadas (DX12)",
    "Draws the GPU counts by itself, in lists the game keeps (DX12)": "Dibujos que cuenta la propia gráfica, en listas que el juego conserva (DX12)",
    "the memory use never settled between laps": "el consumo no se quedó quieto entre vueltas",
    "after {n} made and let go, it stops growing or keeps less than {kb} KB of each: {mb} MB": "tras {n} creados y soltados deja de crecer o guarda menos de {kb} KB de cada uno: {mb} MB",
    "it only grew at the end, so it is not known whether it goes on: {mb} MB": "solo creció al final, y no se sabe si sigue: {mb} MB",
    "the memory use never settled after writing again": "el consumo no se quedó quieto tras volver a escribir",
    "it changed the protection of read-only pages, which MEM_RESET must ignore": "cambió la protección de páginas de solo lectura, que MEM_RESET debe ignorar",
    "it keeps some of each one let go, about {kb} KB, and no ceiling was seen: {mb} MB": "guarda algo de cada uno que se suelta, unos {kb} KB, y no se le vio tope: {mb} MB",
    "it gave the memory back, but once written again only {mb} of {size} MB count: macOS sees less than the game uses":
        "devolvió la memoria, pero al escribirla otra vez solo cuentan {mb} de {size} MB: macOS ve menos de lo que usa el juego",
    "it announces {mb} MB of its own and {other} MB shared, and the Mac has {ram} for both": "anuncia {mb} MB propios y {other} MB compartidos, y el Mac tiene {ram} para los dos",
    "the graphics memory limit of the Mac (iogpu.wired_limit_mb) was not the same": "el tope de memoria gráfica del Mac (iogpu.wired_limit_mb) no era el mismo",
    "2048 ways of reading a texture at once (DX12)": "2048 formas de leer una textura a la vez (DX12)",
    "40 query heaps for GPU times at once (DX12)": "40 grupos de medidas de tiempo de la gráfica a la vez (DX12)",
    "it samples wrong even with few samplers: running out of them is not the cause": "lee mal incluso con pocos samplers: la causa no es que se acaben",
    "with {count} different samplers at once, {n} of {count} read the wrong place and no call failed":
        "con {count} samplers distintos a la vez, {n} de {count} leen donde no es y ninguna llamada falló",
    "{count} different samplers at once, and all read the right place": "{count} samplers distintos a la vez, y todos leen donde deben",
    "the GPU time came back as 0 in {n} of {count} query heaps": "el tiempo de la gráfica volvió como 0 en {n} de {count} grupos de medidas",
    "{count} query heaps for GPU times at once, and all answer": "{count} grupos de medidas de tiempo a la vez, y todos responden",
    "it refuses more query heaps for GPU times after {n} of {count} ({hr:#x}), with memory to spare":
        "rechaza más grupos de medidas de tiempo tras {n} de {count} ({hr:#x}), y sobraba memoria",
    "the Mac ran out of memory or lost the graphics while releasing ({hr:#x})": "el Mac se quedó sin memoria o sin gráfica al soltar ({hr:#x})",
    "it refuses a valid call ({hr:#x})": "rechaza una llamada válida ({hr:#x})",
    "it lost content it had to keep": "perdió contenido que debía conservar",
    "it does not let the content be asked back ({hr:#x})": "no deja recuperar ({hr:#x})",
    "asking the content back failed ({hr:#x})": "falló al recuperar ({hr:#x})",
    "it does not say whether the content was lost ({n} of {count} without an answer)":
        "no dice si el contenido se perdió ({n} de {count} sin respuesta)",
    "it says the content is intact, and it changed ({n} of {count})": "dice que el contenido sigue intacto y cambió ({n} de {count})",
    "the memory use could not be read": "no se pudo leer el consumo",

    # macos
    "memory can be read only on a Mac": "la memoria solo se puede leer en un Mac",
    "macOS did not answer {name}": "macOS no contestó {name}",
    "the memory of a process could not be read: {why}": "no se pudo leer la memoria de un proceso: {why}",
    "the list of processes could not be read": "no se pudo leer la lista de procesos",
    "could not check that the game closed, look at it yourself: {why}": "no se pudo comprobar que el juego se cerró, míralo tú: {why}",

    "not measured: {why}": "no se midió: {why}",

    # restos de una medición cortada
    "{path} was left by a memgov that was killed: if none is measuring now, delete it":
        "{path} lo dejó un memgov que se cerró a la fuerza: si no hay ninguno midiendo, bórralo",
    "folder of the game without leftovers of memgov": "carpeta del juego sin restos de memgov",
    "if memgov is not measuring now, delete {paths}": "si memgov no está midiendo ahora, borra {paths}",
    "program of a game: looks for leftovers of a memgov that was killed": "programa de un juego: busca restos de un memgov cerrado a la fuerza",
    "the {size} MB filled cannot be seen from outside (+{seen} MB)": "los {size} MB llenos no se ven desde fuera (+{seen} MB)",
    "it gave the memory back": "devolvió la memoria",
    "it gave the memory back in {s} s": "devolvió la memoria en {s} s",
    "its command lists take only {mb} MB": "sus listas de órdenes ocupan solo {mb} MB",
    "its finished lists hold {mb} MB for indirect draws while the game has them, and it gives them back":
        "sus listas ya terminadas ocupan {mb} MB por los dibujos indirectos mientras el juego las tiene, y los devuelve",
    "its finished lists hold {mb} MB for indirect draws, and {s} s after letting them go it keeps {kept} MB":
        "sus listas ya terminadas ocupan {mb} MB por los dibujos indirectos, y {s} s después de soltarlas conserva {kept} MB",
    "after {s} s it keeps {kept} of the {took} MB its command lists took, with none left": "a los {s} s conserva {kept} de los {took} MB que ocuparon sus listas de órdenes, sin que quede ninguna",
    "it gave the memory back, {mb} MB in {s} s": "devolvió la memoria, {mb} MB en {s} s",
    "it gives it back slowly: after {s} s it still keeps {kept} MB": "la devuelve despacio: a los {s} s aún conserva {kept} MB",
    "after {s} s it keeps {kept} MB, having destroyed textures of {size} MB": "a los {s} s conserva {kept} MB tras destruir texturas de {size} MB",
    "the memory use never settled before releasing": "el consumo no se quedó quieto antes de soltar",
    "it answers well, but gives nothing back in 5 s": "responde bien, pero no devuelve nada en 5 s",
    "it gave back a part ({share:.0%})": "devolvió una parte ({share:.0%})",
    "the old level is still there when the new one arrives: {more} MB extra, with {size} in use":
        "lo viejo sigue ahí cuando llega lo nuevo: {more} MB de más, con {size} en uso",
    "it releases in time: {more} MB extra, with {size} in use": "suelta a tiempo: {more} MB de más, con {size} en uso",
    "it gives no memory limit": "no da un límite de memoria",
    "it gives the limit ({mb} MB), but not the notice of changes": "da el límite ({mb} MB), pero no el aviso de cambios",
    "it refuses the notice of changes ({hr:#x})": "rechaza el aviso de cambios ({hr:#x})",
    "it announces {mb} MB and the Mac has {ram}": "anuncia {mb} MB y el Mac tiene {ram}",
    "it announces {mb} MB; not tested with the Mac short of memory": "anuncia {mb} MB; con el Mac en alerta no se ha probado",
    "no repetition was made": "no se hizo ninguna repetición",
    "it changes between repetitions: {votes}": "cambia entre repeticiones: {votes}",
    "the card says the same, but two different Wines answered ({a} and {b})":
        "la ficha dice lo mismo, pero respondieron dos Wine distintos ({a} y {b})",
    "each layer brings its own Wine: mem_reset compares Wine, not the graphics part":
        "cada capa trae su Wine: mem_reset compara Wine, no la parte gráfica",
    "one was measured on battery and the other plugged in": "uno se midió con batería y el otro con corriente",
    "a report was interrupted: its changes may not come from the layer": "un informe se interrumpió: sus cambios pueden no ser de la capa",
    "a report has fewer than 3 repetitions: it is only a hint": "un informe tiene menos de 3 repeticiones: solo orienta",
    "unknown verdict in {probe}: {verdict}": "veredicto desconocido en {probe}: {verdict}",

    # fase A: modos, grupos, limpieza, swap y cerrojo
    "preset of probes and repetitions: deterministic, quick, daily or precise": "perfil de pruebas y repeticiones: deterministic, quick, daily o precise",
    "only probes in this area; it can be repeated": "solo pruebas de esta área; se puede repetir",
    "only DirectX 11 or DirectX 12 probes": "solo pruebas de DirectX 11 o DirectX 12",
    "compare even if the version of memgov, macOS or Wine differs, showing a warning": "compara aunque cambie la versión de memgov, macOS o Wine, mostrando un aviso",
    "no probe matches those filters": "ninguna prueba coincide con esos filtros",
    "wrote {mb} MB to disk": "escribió {mb} MB en disco",
    "another memgov measurement is already running on this Mac": "ya hay otra medición de memgov en marcha en este Mac",
    "Mac swap below {mb} MB": "swap del Mac por debajo de {mb} MB",
    "the Mac already has {mb} MB in swap: close programs before measuring": "el Mac ya tiene {mb} MB en el swap: cierra programas antes de medir",
    "removes leftover caches, temporary Wine prefixes and discarded screenshots": "borra cachés huérfanas, prefijos temporales de Wine y capturas descartadas",
    "Finds and removes leftover caches, temporary Wine prefixes and, with --screenshots, discarded PNGs. Reports (.json) are never touched.":
        "Busca y borra cachés huérfanas, prefijos temporales de Wine y, con --screenshots, PNGs descartados. Nunca toca los informes (.json).",
    "folder of results to scan when using --screenshots": "carpeta de resultados donde buscar al usar --screenshots",
    "also include PNG screenshots inside discarded folders": "incluir también capturas PNG dentro de carpetas descartadas",
    "actually delete what was found (without it, only shows what would be removed)": "borrar de verdad lo encontrado (sin esto, solo muestra lo que se borraría)",
    "cache": "caché",
    "Wine prefix": "prefijo de Wine",
    "screenshot": "captura",
    "nothing to clean": "nada que limpiar",
    "[{kind}] {mb:6.1f} MB  {path}": "[{kind}] {mb:6.1f} MB  {path}",
    "... and {n} more items": "... y {n} elementos más",
    "would free {mb:.1f} MB across {n} items; run again with --yes to delete": "liberaría {mb:.1f} MB en {n} elementos; vuelve a correrlo con --yes para borrar",
    "freed {mb:.1f} MB across {n} items": "liberados {mb:.1f} MB en {n} elementos",

    # fase B: footprint, lecturas crudas y comparar A vs B
    "the report has no saved raw readings": "el informe no tiene lecturas crudas guardadas",
    "memory breakdown at end: own {own_mb} MB   graphics {graphics_mb} MB   other {other_mb} MB":
        "reparto de memoria al final: propia {own_mb} MB   gráfica {graphics_mb} MB   resto {other_mb} MB",
    "uses more": "gasta más",
    "the second version uses more memory": "la segunda versión gasta más memoria",
    "the second version uses less memory": "la segunda versión gasta menos memoria",
    "no clear difference in memory": "sin diferencia clara en memoria",
    "reports of the first version or layer": "informes de la primera versión o capa",
    "reports of the second version or layer": "informes de la segunda versión o capa",
    "use either --base with --limited, or --before with --after": "usa --base con --limited, o --before con --after",
    "A vs B: {verdict} ({meaning})": "A frente a B: {verdict} ({meaning})",
    "own memory (footprint): {before} → {after} MB ({change:+.1f} %)": "memoria propia (footprint): {before} → {after} MB ({change:+.1f} %)",
    "graphics memory (footprint): {before} → {after} MB": "memoria gráfica (footprint): {before} → {after} MB",
    "peak memory: {before} → {after} MB": "memoria máxima: {before} → {after} MB",
    "second layer card, to compare two versions or layers instead of using --limit-mb":
        "ficha de la segunda capa, para comparar dos versiones o capas en vez de usar --limit-mb",
    "folder of the second version or layer, to compare A vs B": "carpeta de la segunda versión o capa, para comparar A frente a B",
    "--root-b and --target-b cannot be used with --launch": "--root-b y --target-b no se pueden usar con --launch",
    "version A": "versión A",
    "version B": "versión B",

    # fase C: panel web local en vivo
    "opens a local web dashboard to view reports and live measurements":
        "abre un panel web local para ver informes y mediciones en vivo",
    "Opens a local live web dashboard to inspect exams, sessions and A vs B comparisons.":
        "Abre un panel web local en vivo para inspeccionar exámenes, sesiones y comparaciones A frente a B.",
    "folder with saved reports (default: results)": "carpeta con informes guardados (por defecto: results)",
    "local port to listen on (default: 8765)": "puerto local en el que escuchar (por defecto: 8765)",
    "open the dashboard in the default browser": "abrir el panel en el navegador por defecto",
    "port must be between 0 and 65535": "el puerto debe estar entre 0 y 65535",
    "memgov live listening on {url} (Ctrl+C to stop)": "memgov live escuchando en {url} (Ctrl+C para parar)",

    # fase E: prueba pipelines12
    "Graphics pipelines with input layouts made and let go (DX12)":
        "Pipelines gráficos con input layouts creados y soltados (DX12)",
    "an input layout adds {mb} MB across {count} live pipelines (about {kb} KB each; {plain} vs {with_layout} MB)":
        "un input layout añade {mb} MB en {count} pipelines vivos (unos {kb} KB cada uno; {plain} frente a {with_layout} MB)",
    "{count} live pipelines without and with input layout took {plain} and {with_layout} MB, and stayed flat after release ({mb} MB)":
        "{count} pipelines vivos sin y con input layout ocuparon {plain} y {with_layout} MB, y se mantuvieron estables tras soltarlos ({mb} MB)",

    # 0.7.1: --live y --under-pressure
    "hold bounded RAM pressure in the background to test whether the layer releases reserves":
        "mantener presión de RAM acotada en segundo plano para probar si la capa suelta reservas",
    "start the local web dashboard and stream readings in real time":
        "arrancar el panel web local y enviar las lecturas en tiempo real",
    "warning: --under-pressure held {mb} MB, but macOS memory pressure stayed normal ({before} → {peak}); reserves may not have been triggered":
        "aviso: --under-pressure retuvo {mb} MB, pero la presión de memoria de macOS siguió normal ({before} → {peak}); puede que las reservas no se activaran",
    "under pressure: held {mb} MB, macOS memory pressure {before} → {peak}":
        "bajo presión: retuvo {mb} MB, presión de memoria de macOS {before} → {peak}",
}
