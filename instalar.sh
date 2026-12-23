#!/usr/bin/env bash
# Prepara el taller: comprueba lo que hace falta, compila los trucos y crea config.ini. Se puede repetir sin miedo.
set -u
cd "$(dirname "$0")"
mal=0
ok()  { printf '  \033[32m✔\033[0m %s\n' "$1"; }
no()  { printf '  \033[31m✘\033[0m %s\n' "$1"; mal=1; }
ojo() { printf '  \033[33m!\033[0m %s\n' "$1"; }

echo "Comprobando…"
command -v python3 >/dev/null && ok "Python 3" || no "Falta Python 3"
python3 -c 'import yaml' 2>/dev/null && ok "PyYAML" || no "Falta PyYAML (Arch: sudo pacman -S python-yaml · Debian/Ubuntu: sudo apt install python3-yaml)"
python3 -c 'import PIL' 2>/dev/null && ok "Pillow (fotos)" || ojo "Sin Pillow: no podrás sacar fotos de los coches (python-pillow / python3-pil)"
command -v wine >/dev/null && ok "Wine" || no "Falta Wine"

[ -f config.ini ] || { cp config.ejemplo.ini config.ini; ojo "Creé config.ini: ábrelo y pon la carpeta del juego y la de Attribulator"; }

# lo que dice config.ini (lo mismo que lee el taller)
leer() { python3 - "$1" <<'EOF'
import configparser, os, sys
c = configparser.ConfigParser(); c.read('config.ini', encoding='utf-8')
print(os.path.expanduser(os.environ.get('NFS_' + sys.argv[1].upper()) or c.get('taller', sys.argv[1], fallback='')))
EOF
}
juego=$(leer juego); attr=$(leer attribulator)
[ -f "$juego/GLOBAL/attributes.bin" ] && ok "Juego en $juego" || no "No encuentro el juego en «$juego» (pon en config.ini la carpeta que tiene speed.exe)"
case "$attr" in
  [A-Za-z]:\\*) ojo "Attribulator con ruta de Wine ($attr): no lo compruebo" ;;
  *) [ -f "$attr" ] && ok "Attribulator" || no "No encuentro Attribulator.CLI.exe en «$attr» (descárgalo de https://github.com/NFSTools/Attribulator/releases)" ;;
esac

echo "Compilando los trucos en vivo (dinero, velocidad, coche en uso)…"
if command -v i686-w64-mingw32-gcc >/dev/null; then
  for f in enuso dinero mem; do
    i686-w64-mingw32-gcc -O2 -o "taller/trucos/$f.exe" "taller/trucos/$f.c" && ok "$f.exe" || no "No compiló $f.c"
  done
else
  ojo "Sin mingw-w64 (i686-w64-mingw32-gcc): el taller funciona, pero sin los trucos con el juego abierto"
fi

echo
if [ $mal = 0 ]; then echo "Todo listo. Arranca con: ./taller.sh"; else echo "Arregla lo marcado con ✘ y vuelve a ejecutar ./instalar.sh"; fi
exit $mal
