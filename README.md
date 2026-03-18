# Suite local de IA con llama.cpp · versión 3

Este repositorio reúne **tres modos** en una sola aplicación web:

- **chat**: conversación general con el modelo local.
- **rag**: recuperación de contexto desde una base de conocimiento editable.
- **agentia**: agente SQL que consulta un CSV y explica el resultado.

La versión 3 añade tres mejoras importantes desde la propia interfaz:

- **selector de modelo** sin editar `.env`
- **editor web de la base de conocimiento**
- **subida de CSV y PDF** desde la página

## 1. Qué incluye el proyecto

- `docker-compose.yml`: levanta `llama-server` y la app web.
- `Dockerfile.app`: construye la app FastAPI.
- `app/main.py`: backend unificado con chat, RAG y agente SQL.
- `app/static/`: interfaz web con selector de modo y de modelo.
- `docs/knowledge_base.txt`: base de conocimiento del modo RAG.
- `docs/system_prompt_*.txt`: prompts para los distintos modos.
- `data/facturas.csv`: dataset de ejemplo para el modo agente SQL.
- `models/`: carpeta donde debes colocar tu modelo GGUF.
- `scripts/`: scripts de arranque y parada para Windows y Linux.

## 2. Requisitos

### Windows
- Docker Desktop instalado y funcionando.
- PowerShell o terminal compatible.

### Linux
- Docker Engine y Docker Compose Plugin.
- Permisos para ejecutar `docker compose`.

## 3. Modelo recomendado

Para replicar la configuración que ya probaste:

- `Llama-3.2-3B-Instruct-Q4_K_M.gguf`

Debes colocarlo en la carpeta `models/`:

```text
models/
└── Llama-3.2-3B-Instruct-Q4_K_M.gguf
```

## 4. Primer arranque

### Paso 1. Clonar el repositorio

```bash
git clone <TU_REPO_GIT>
cd <TU_REPO_GIT>
```

### Paso 2. Crear el archivo `.env`

#### Linux

```bash
cp .env.example .env
```

#### Windows PowerShell

```powershell
Copy-Item .env.example .env
```

### Paso 3. Revisar `.env`

```env
APP_MODE=rag
MODEL_FILE=Llama-3.2-3B-Instruct-Q4_K_M.gguf
LLM_BASE_URL=http://llama-server:8080/v1
LLM_PORT=8080
APP_PORT=8000
LLAMA_CTX_SIZE=2048
TEMPERATURE=0.6
TOP_P=0.9
MAX_TOKENS=512
RAG_TOP_K=2
```

### Paso 4. Levantar el proyecto

```bash
docker compose up --build -d
```

## 5. URLs útiles

- App web: `http://localhost:8000`
- Salud de la app: `http://localhost:8000/health`
- Modelos disponibles: `http://localhost:8000/models`
- Modelos de llama.cpp: `http://localhost:8080/v1/models`

## 6. Qué puedes hacer desde la interfaz

### Seleccionar el modo
En la parte izquierda puedes alternar entre:

- **Chat simple**
- **RAG**
- **Agente SQL**

Cada modo mantiene su historial local en el navegador.

### Seleccionar el modelo
En la misma interfaz puedes elegir cualquiera de los modelos que expone `llama.cpp` en ese momento.

Esto te permite, por ejemplo, probar varios GGUF sin reiniciar la app.

### Editar la base de conocimiento
En el panel **Base de conocimiento** puedes:

- editar el texto directamente
- guardar cambios
- recargar el contenido actual

Cada documento se separa con una línea en blanco.

Ejemplo:

```text
Lostsys desarrolla aplicaciones corporativas.

Lostsys imparte formación en IA y DevOps.

Lostsys ayuda a implantar procesos de CI/CD.
```

### Subir documentos al RAG
También puedes subir desde la web:

- `.txt`
- `.md`
- `.pdf`
- `.csv`

Tienes dos modos:

- **Añadir** al conocimiento actual
- **Reemplazar** toda la base actual

Los PDF se extraen automáticamente y se convierten en texto para indexarlos.

### Subir el CSV del agente SQL
En el panel **Dataset CSV** puedes sustituir `data/facturas.csv` por otro archivo `.csv`.

Después verás:

- nombre del archivo activo
- columnas detectadas
- una vista previa de las primeras filas

## 7. Cómo funciona cada modo

### Chat simple
Envía la conversación al modelo seleccionado con un prompt base.

### RAG
1. Lee `docs/knowledge_base.txt`.
2. Reindexa los documentos en Chroma cuando guardas o subes contenido.
3. Recupera los fragmentos más relevantes.
4. Construye un contexto.
5. Envía la pregunta al modelo seleccionado.

### Agente SQL
1. Inspecciona las columnas del CSV.
2. Pide al LLM que genere una consulta SQL `SELECT`.
3. Ejecuta la consulta con DuckDB.
4. Pide al modelo que explique brevemente el resultado.

## 8. Estructura del repositorio

```text
.
├── app/
│   ├── main.py
│   └── static/
│       ├── css/app.css
│       ├── js/app.js
│       └── index.html
├── data/
│   └── facturas.csv
├── docs/
│   ├── knowledge_base.txt
│   ├── system_prompt_agentia.txt
│   ├── system_prompt_chat.txt
│   └── system_prompt_rag.txt
├── models/
│   └── .gitkeep
├── scripts/
│   ├── start.ps1
│   ├── start.sh
│   ├── stop.ps1
│   └── stop.sh
├── .env.example
├── .gitignore
├── Dockerfile.app
├── docker-compose.yml
└── requirements.txt
```

## 9. Arranque y parada rápida

### Linux

```bash
./scripts/start.sh
./scripts/stop.sh
```

### Windows PowerShell

```powershell
./scripts/start.ps1
./scripts/stop.ps1
```

## 10. Siguientes mejoras posibles

- autenticación básica
- varios datasets CSV seleccionables
- carga de DOCX además de PDF
- persistencia de conversaciones en backend
- citas y fuentes mostradas en el modo RAG
