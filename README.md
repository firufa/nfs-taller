# Taller NFS Most Wanted

Página web local para cambiar las estadísticas de los coches de **Need for Speed: Most Wanted (2005)** en Windows o en Linux (con Wine), con barras, sin tocar archivos a mano.

- **Coches:** potencia, revoluciones, agarre, frenos, nitro, peso, dirección, aerodinámica, marchas, suspensión. El botón «Mejor versión» pone cada coche al máximo sin que derrape ni vuelque.
- **Herramientas con el juego abierto:** dinero, desbloquear la tienda y velocidad del juego (cámara lenta o acelerada).
- **Herramientas con el juego cerrado:** persecuciones (tranquila, kamikaze…), modos locos (hielo, gravedad lunar…), cámara, todos los coches iguales y las opciones de Extra Options.
- **A prueba de errores:** antes de cada cambio hace una copia de seguridad y comprueba que el juego lee bien el resultado. «Volver todo a la normalidad» deja el juego como venía.

## Instalación en Windows

1. Instala **Python 3** desde [python.org](https://www.python.org/downloads/). En el instalador, marca **«Add python.exe to PATH»**.
2. Descarga **Attribulator** de [sus versiones](https://github.com/NFSTools/Attribulator/releases) y descomprímelo, por ejemplo en `C:\Herramientas\Attribulator`.
3. Descarga este proyecto: botón verde **Code → Download ZIP** y descomprímelo.
4. Haz doble clic en **`instalar.bat`**. Instala lo que falta, descarga los trucos y abre `config.ini` en el Bloc de notas: escribe la carpeta del juego (la que tiene `speed.exe`) y la de `Attribulator.CLI.exe`, guarda y cierra.
5. Haz doble clic en **`taller.bat`**. Se abre la página en el navegador.

## Instalación en Linux

Necesitas **Python 3**, **PyYAML** y **Wine** (Arch: `sudo pacman -S python-yaml wine` · Debian/Ubuntu: `sudo apt install python3-yaml wine`), el juego instalado con Wine y [Attribulator](https://github.com/NFSTools/Attribulator/releases).
Opcional: **mingw-w64**, para compilar los trucos en vivo, y **Pillow** con Hyprland y grim, para sacar fotos de los coches desde el juego.

```bash
git clone https://github.com/firufa/nfs-taller.git
cd nfs-taller
./instalar.sh      # la 1.ª vez crea config.ini: ábrelo, pon la carpeta del juego y la de Attribulator, y repite
./taller.sh        # abre http://127.0.0.1:8790 en el navegador
```

## Cómo se usa

1. Elige un coche a la izquierda, mueve las barras y pulsa **Guardar cambios**. Para deshacerlo, pulsa **Volver a fábrica**.
2. Cierra el juego antes de guardar: con el juego abierto no se puede, y el taller te lo dice.
3. Si algo va mal: **Herramientas → Volver todo a la normalidad**.

**Importante, la primera vez:** al arrancar por primera vez, el taller guarda en `datos/original/` una copia del juego **tal como está**. Esa copia es lo que luego llama «de fábrica». Arranca el taller con el juego sin modificar.

### Coches de mod añadidos después

Si instalas un coche de mod que sustituye a otro con un guion de Attribulator (`.nfsms`), copia ese guion en `datos/original/añadidos/`. Así su «fábrica» serán los números del mod, no los del coche viejo. Los guiones se aplican en orden alfabético.

## Dónde queda cada cosa

```
instalar.sh, taller.sh     instalar y arrancar (Linux)
instalar.bat, taller.bat   instalar y arrancar (Windows)
config.ejemplo.ini         ejemplo de configuración (tu copia: config.ini, no se sube a git)
taller/taller.py           servidor (Python, sin dependencias aparte de PyYAML)
taller/leer_juego.py       lee la lista de coches y los textos del juego
taller/web/index.html      la página
taller/trucos/*.c          trucos en vivo (leen y escriben la memoria del juego abierto)
datos/limites.json         hasta dónde llega cada barra (probado en el juego)
datos/nombres.json         nombres a mano para coches que el juego no nombra bien
datos/original/            copia original del juego (se crea sola)
datos/copias/              copias de seguridad de cada cambio
docs/COMO-FUNCIONA.md      notas técnicas del juego
```

Prueba rápida sin abrir la página: `cd taller && python3 taller.py --probar`.

## ¿Y Docker?

No se usa a propósito. El taller tiene que ver el juego en marcha y leer su memoria, y escribir en su carpeta. Dentro de un contenedor haría falta compartir el juego, los procesos y el escritorio: sería más difícil de usar, no más fácil. Con los dos archivos de instalar y arrancar basta.

## Avisos

- Solo para jugar en solitario. Cambia archivos del juego: las copias de seguridad están en `datos/copias/`.
- Probado con NFS Most Wanted 1.3 (Black Edition con REDUX) en Arch Linux con Wine. En Windows debería funcionar igual, pero aún no se ha probado allí: si algo falla, abre un *issue*. Las direcciones de memoria de los trucos son las de la versión 1.3.
- Este repositorio no incluye nada del juego ni de Attribulator: cada uno pone los suyos.
