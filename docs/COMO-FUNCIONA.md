# Cómo funciona por dentro

Notas técnicas para quien quiera tocar el código. `J` = carpeta del juego (la que tiene `speed.exe`).


Herramienta de estudio: `taller/leer_juego.py` (lista de coches, textos, hashes `bh` y `vlt`, con autocomprobación).

## 1. Dónde está cada dato

| Qué | Archivo | Cómo se lee |
|---|---|---|
| Lista oficial de coches (169 tipos) | `J/GLOBAL/GlobalB.lzc`, bloque 0x34600 CarTypeInfos | registros de 0xD0 bytes tras relleno 0x11: nombre 0–16, modelo base 16–32, geometría 32–64, marca 64–80, id u32 en 144, uso u32 en 152 |
| Uso del coche (campo 152) | — | 0x79602673 = carreras (129), 0x66db297e = tráfico (19), 0x9f61 y 0xae00b390 = policía/helicóptero (10+10), 0x911b6387 = 1 |
| Estadísticas | `J/GLOBAL/attributes.bin` (+ `gameplay.bin/.lzc`) | Attribulator `unpack` → yml (clases `pvehicle`, `engine`, `tires`, `brakes`, `chassis`, `transmission`, `induction`, `ecar`…) |
| Tienda (precio, marca, desbloqueo) | `J/GLOBAL/FE_ATTRIB.bin` (MAYÚSCULAS) | clase `frontend`: `Cost`, `manufacturer`, `UnlockedAt`, `IsCustomizable` |
| Nombres en pantalla | `J/LANGUAGES/Spanish.bin` (y `English.bin`) | bloque 0x39000: cabecera (0x20, n, desp. tabla, desp. textos), tabla (hash bh, desp.) |
| Etiquetas legibles | `J/LANGUAGES/Labels.bin` | lista de nombres; desactualizada (no trae las de los mods) |
| Modelo 3D / texturas / vinilos | `J/CARS/<NOMBRE>/GEOMETRY.BIN, TEXTURES.BIN, VINYLS.BIN` | Most Wanted Geometry Tool → FBX (sin probar) |
| Piezas por coche (Unlimiter) | `J/scripts/UnlimiterData/<NOMBRE>.ini` | solo coches de mods/tráfico |
| Coches de la partida | `J/1/NFS Most Wanted/<perfil>/<perfil>` | registros 0x14: handle, FEKey (vlt), VehicleKey (vlt), FilterBits, customización u8, índice carrera u8, relleno cdcd |
| Coches en memoria (juego abierto) | `[[0x91CF90]+0x10]+0x414`, 200 × 0x14 | igual que en la partida; dinero en `+0xB4` |
| **Coche en uso** | memoria `[[0x91CF90]+0x10]+0xA8` = handle; partida: desplazamiento 0x4034 | handle → registro de la tabla → FEKey → coche (CONFIRMADO 22-dic con el GTI en pantalla) |

## 2. Cómo es una ficha de coche (`pvehicle`)
- Hereda de un padre (`racers` para los de carreras: 120 en datos). Lo que no define lo hereda (p. ej. el NITRO no es de
  cada coche: lo heredan todos de `nos_base`/`nos_top` → para nitro por coche hay que AÑADIR el campo al coche).
- Cada pieza tiene 2 niveles: `[0]` = de serie, `[1]` = mejoras al máximo (`0xCDDF1355` = `<coche>_top`). El juego
  mezcla entre los dos según las mejoras compradas (`engine_upgrades: 4`…). Cambiar «la potencia» = cambiar los dos
  proporcionalmente (decidido para el programa).
- `induction` (turbo) tiene 3: default, `<coche>_base`, `<coche>_top`.
- Valores reales del AE86 (mod): par 72–161 Nm en 9 tramos hasta MAX_RPM 8500 (RED_LINE 7500), MASS 1000,
  frenos 525/550, agarre dinámico 1,5/1,6 (estático 1,7/1,8), DRAG 0,22, marchas 3,483/1,85/1,3/1,05/0,825, final 4,9.

## 3. Nombres de los coches (cómo los saca el programa)
1. `CARNAME_<MARCA>_<MODELO BASE>` buscado con hash `bh` en Spanish.bin y, si no, en English.bin (los de Fast &
   Furious solo se instalaron en inglés). Cubre 79+ de 129.
2. Si no: etiqueta de Labels.bin cuyo final, sin `_`, sea EXACTAMENTE el modelo (CARRERA_GT, DB9, HUAYRA_BC…).
   NO usar parecidos: daban nombres equivocados (SLR→«SL 55», A3→«A4»).
4. El programa lee la lista CADA VEZ que se abre → coches añadidos o quitados salen solos.

## 4. Trampas encontradas en el estudio (ya resueltas)
- AE86: `copy_node induction … corolla_top` creó un repetido porque REDUX tenía uno sin nombre legible → arreglado
  borrando antes el `induction corolla` de REDUX. Comprobación obligatoria tras escribir: `unpack` sin errores.
- Attribulator guarda `fe_attrib.bin` en minúsculas: copiarlo ENCIMA de `FE_ATTRIB.bin` (el precio del AE86 no se
  había puesto). 

## 6. Cuántos coches y fotos
- Editables = tipo «carreras» de la lista oficial QUE TENGAN ficha `pvehicle`: **120** hoy. Sin ficha (no se ofrecen):
  tráfico (CEMTR, GARB, PIZZA, TAXI, MINIVAN, PICKUPA) y 3 mods a medias (BMWM2, FERRARI360, FERRARI575SA).
- El juego NO trae fotos de coches, solo el logotipo de cada modelo (`SECONDARY_LOGO_<NOMBRE>` en FrontB.lzc).
  el nombre del coche EN USO leído de la memoria (+0xA8) → imposible que quede la foto de otro coche. Sin foto: la imagen
  de vista previa del mod si la hay, si no el logotipo y «sin foto todavía». Coche quitado → su foto se ignora.


## Más detalles
- **Carrera rápida → Carrera personalizada → Circuito → pista → opciones → elegir coche**, categoría **«De serie» = 131 coches**
  (todos los de carreras, policía incluida). El coche a la vista está en el handle `[0x91CF90]+0x44` (no en +0xA8, que es el del
  refugio). `enuso.exe` lo da como `rapida <FEKey> <VehicleKey>`. Encontrado comparando la memoria al pasar coches (buscar.c).
- Cada registro de la tabla trae **FEKey y VehicleKey**; según el coche, el que coincide con `vlt(<pvehicle>)` es uno u otro
  (fiat131abarth → VehicleKey; copgto → FEKey). El taller prueba los dos.
- 3 coches tienen el **modelo con otro nombre de datos**: FERRARI360 → `360spider`, FERRARI575SA → `575sa`, BMWM2 → `bmwm2f87`
  (se encuentran por el campo MODEL propio, solo entre hijos de `racers`). Con ellos la lista son 133: los 131 + `traf159ti` y
  `rx8speedt`, que no salen en la Carrera rápida (sin foto salvo que estén en el garaje).
- Policía = cualquier coche que herede de `cops` (también los de incógnito: copghost → copmidsize → cops).
- Ajustes nuevos: chassis (DRAG_COEFFICIENT, AERO_COEFFICIENT, RIDE_HEIGHT, SPRING_STIFFNESS), transmission (FINAL_GEAR,
  TORQUE_SPLIT 0 = trasera, 1 = delantera; SHIFT_SPEED), tires STEERING, brakes EBRAKE.
- «Volver a fábrica» copia los números exactos de la copia antes-manejo (curva del motor y nivel al máximo incluidos), no proporciones.
- **22-dic: cierre al sacar el Corolla a la calle.** El nitro propio quedó con `ClassKey` vacío en las referencias del pvehicle
  (add_field no lo pone). Arreglo: `update_field pvehicle <coche> nos[i] ClassKey nos`. El taller ya lo escribe siempre y, antes de
  tocar el juego, comprueba que ninguna pieza del coche quede sin tipo. Copia del estado roto en `datos/copias/*-corolla-con-error`.
