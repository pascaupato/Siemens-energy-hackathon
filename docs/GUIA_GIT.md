# Guía de git del equipo

Repo: **github.com/pascaupato/Siemens-energy-hackathon** (privado). Rama principal: `master`.
Si no tienes acceso, pásale tu usuario de GitHub a Alberto y acepta la invitación (te llega por correo y en github.com/notifications).

## 0. Una sola vez: clonar

```bash
git clone https://github.com/pascaupato/Siemens-energy-hackathon.git
cd Siemens-energy-hackathon
git config user.name  "Tu Nombre"
git config user.email "tu-email-de-github"
pip install pandas numpy          # y Node 18+ para los tests
./run_tests.sh                    # comprobar que todo pasa antes de tocar nada
```
Si `git clone` pide contraseña, GitHub ya no acepta la de la cuenta. Usa `gh auth login` (GitHub CLI) o un token personal (Settings → Developer settings → Personal access tokens).

## 1. Cada vez que empiezas algo

```bash
git switch master
git pull                          # traer lo último del equipo
git switch -c tunombre/que-haces  # p. ej. luis/ocultar-caution, aaron/guion-demo
```
Avisa en el grupo: *Parte / Voy a cambiar / Puede afectar a*.

## 2. Añadir y cambiar archivos

- **Código y textos:** edita los archivos normalmente.
- **Archivos nuevos:** colócalos en su carpeta (ver el mapa del README):
  - slides, PDF e imágenes del pitch → `pitch/`
  - documentos → `docs/`
  - material de negocio → `business/`
  - datos de ejemplo → `ejemplos/`
- **Lo que NO se sube:**
  - `keys.local.json` y cualquier clave de API (`GROQ_API_KEY`…)
  - los PDF y CSV oficiales de la organización
  - `cache/`
  - archivos de más de 50 MB (vídeos: compártelos por Drive y pon el enlace en `docs/`)

Mira qué has cambiado:
```bash
git status                        # lista de archivos cambiados / nuevos
git diff                          # el detalle de los cambios
```

## 3. Hacer un commit

```bash
./run_tests.sh                    # tiene que salir todo en verde si has tocado código
git add ruta/al/archivo           # o varios; "git add ." añade todo lo de la carpeta actual (mira antes git status)
git commit -m "Oculta Caution por defecto en Settings"
```
**Buen mensaje:** en una línea, qué cambia y para qué, en presente (*"Añade botón Refresh from API"*, no *"cambios"*). Si arreglas un fallo, añade un test.

## 4. Subirlo y pedir que se junte (PR)

```bash
git push -u origin tunombre/que-haces
```
GitHub te devuelve un enlace. Ábrelo y pulsa **Create pull request** hacia `master`. Pon una frase de qué hace y cómo se prueba. Alberto o Adrián lo revisan y lo juntan.

¿Más cambios en el mismo PR? Haz `commit` y `push` en la misma rama y el PR se actualiza solo.

## 5. Problemas típicos

| Problema | Qué hacer |
|---|---|
| `git pull` dice que hay conflictos | Abre los archivos marcados (`<<<<<<<`), deja la versión correcta, `git add` y `git commit`. Si dudas, avisa antes de forzar nada |
| Has trabajado en `master` sin querer | `git switch -c tunombre/algo` (te llevas los cambios a una rama nueva) y sigue desde el paso 3 |
| Quieres descartar un cambio local de un archivo | `git restore ruta/al/archivo` |
| Has hecho commit de algo que no debía (una clave) | **No hagas push.** Avisa a Alberto |
| `push` rechazado ("fetch first") | `git pull` y vuelve a hacer `push` |

## 6. Reglas de hoy

- Nada de zips por WhatsApp: todo pasa por aquí.
- **Nunca** `git push --force` a `master`.
- **Congelación a las 22:00 del 2/12:** a partir de ahí solo se aceptan arreglos de la demo.
- Jueves: arreglos de unidades tras la mentoría → tests → tag `submission` → entrega a las 15:15.

## 7. Agentes de código
Los agentes (Claude Code u otros) siguen [AGENTS.md](../AGENTS.md): rama agent/<área>-<qué>, contratos en docs/INTERFACES.md, tests obligatorios, PR a master y nunca push a master.
