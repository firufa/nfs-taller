# Taller NFS Most Wanted

Página web local para cambiar las estadísticas de los coches de **Need for Speed: Most Wanted (2005)** jugado con Wine en Linux, con barras, sin tocar archivos a mano.

- **Coches:** potencia, revoluciones, agarre, frenos, nitro, peso, dirección, aerodinámica, marchas, suspensión. El botón «Mejor versión» pone cada coche al máximo sin que derrape ni vuelque.
- **Herramientas con el juego abierto:** dinero, desbloquear la tienda y velocidad del juego (cámara lenta o acelerada).
- **Herramientas con el juego cerrado:** persecuciones (tranquila, kamikaze…), modos locos (hielo, gravedad lunar…), cámara, todos los coches iguales y las opciones de Extra Options.
- **A prueba de errores:** antes de cada cambio hace una copia de seguridad y comprueba que el juego lee bien el resultado. «Volver todo a la normalidad» deja el juego como venía.

## Qué necesitas

| | Para qué |
|---|---|
| Linux con **Python 3** y **PyYAML** | el taller |
| **Wine** | para usar Attribulator y los trucos |
| El juego (versión 1.3) instalado | lo que se modifica |
| [Attribulator](https://github.com/NFSTools/Attribulator/releases) (`Attribulator.CLI.exe`) | lee y escribe los datos de los coches |
| *Opcional:* **mingw-w64** | compilar los trucos en vivo (dinero, velocidad) |
| *Opcional:* **Pillow**, Hyprland y grim | sacar fotos de los coches desde el juego |

## Cómo se usa

```bash
git clone <este repositorio> nfs-taller
cd nfs-taller
./instalar.sh      # la 1.ª vez crea config.ini: ábrelo, pon la carpeta del juego y la de Attribulator, y repite
./taller.sh        # abre http://127.0.0.1:8790 en el navegador
```

1. Elige un coche a la izquierda, mueve las barras y pulsa **Guardar cambios**. Para deshacerlo, pulsa **Volver a fábrica**.
2. Cierra el juego antes de guardar: con el juego abierto no se puede, y el taller te lo dice.
3. Si algo va mal: **Herramientas → Volver todo a la normalidad**.

**Importante, la primera vez:** al arrancar por primera vez, el taller guarda en `datos/original/` una copia del juego **tal como está**. Esa copia es lo que luego llama «de fábrica». Arranca el taller con el juego sin modificar.

### Coches de mod añadidos después

Si instalas un coche de mod que sustituye a otro con un guion de Attribulator (`.nfsms`), copia ese guion en `datos/original/añadidos/`. Así su «fábrica» serán los números del mod, no los del coche viejo. Los guiones se aplican en orden alfabético.

## Dónde queda cada cosa

```
instalar.sh, taller.sh     instalar y arrancar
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

No se usa a propósito. El taller tiene que ver el juego en marcha (proceso de Wine y su memoria) y escribir en su carpeta. Dentro de un contenedor haría falta compartir Wine, los procesos y el escritorio, y sería más difícil de usar, no más fácil. Con `./instalar.sh` y `./taller.sh` basta.

## Avisos

- Solo para jugar en solitario. Cambia archivos del juego: las copias de seguridad están en `datos/copias/`.
- Probado con NFS Most Wanted 1.3 (Black Edition con REDUX) en Arch Linux. Las direcciones de memoria de los trucos son las de la versión 1.3.
- Este repositorio no incluye nada del juego ni de Attribulator: cada uno pone los suyos.
