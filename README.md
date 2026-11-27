# Entradas y Salidas de material: de la foto de la etiqueta al Excel

App web para usar desde el móvil:

1. Eliges **ENTRADA** o **SALIDA**.
2. Haces una **foto a la etiqueta** del material.
3. La app lee el **S/N** y el **modelo / nombre del producto**. Usa OCR gratuito (Tesseract) y además lee los
   **códigos de barras / QR / DataMatrix**, que son más fiables: si el código coincide con el S/N leído, se usa el del código.
   Además **aprende cada tipo de etiqueta** (ver apartado 3).
4. Revisas los datos. Si algo se ha leído mal, tocas uno de los textos leídos o lo escribes a mano.
5. Pulsas **Guardar** y se añade una fila nueva al **Excel de OneDrive / SharePoint** con fecha, tipo, S/N y modelo.

Todo funciona en un PC de la empresa (o en un servidor). El OCR se hace en local, sin coste y sin enviar las fotos a nadie.

```
Móvil (navegador) ──foto──▶ PC con la app (OCR + códigos de barras) ──Microsoft Graph──▶ Excel en OneDrive/SharePoint
```

---

## 1. Instalación en Windows

1. Instala **Python 3.11 o superior** desde <https://www.python.org/downloads/> (marca *"Add Python to PATH"*).
2. Instala **Tesseract OCR**: <https://github.com/UB-Mannheim/tesseract/wiki>.
   Durante la instalación, en *Additional language data*, marca **Spanish**.
3. Si al leer códigos de barras sale un error de `libzbar`, instala el
   [Visual C++ Redistributable](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist).
4. Copia `.env.example` como `.env` y rellénalo (ver apartado 2). Si Tesseract no está en el PATH, añade:
   `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe`
5. Haz doble clic en **`iniciar.bat`**. La primera vez instala lo necesario.
6. En el móvil, conectado a la misma red Wi-Fi, abre `http://IP-DEL-PC:8000`.
   Para saber la IP del PC, ejecuta `ipconfig` en una consola y busca *Dirección IPv4*.
   Si no carga, permite el puerto 8000 en el Firewall de Windows.

> Consejo: en el móvil usa *"Añadir a pantalla de inicio"* para tenerla como una app más.

### Con Docker (recomendado para un servidor)

Requisitos: Docker (en Windows, [Docker Desktop](https://www.docker.com/products/docker-desktop/)).

```bash
cp .env.example .env        # y rellénalo (en Windows: copy .env.example .env)
docker compose up -d --build
```

Abre `http://IP-DEL-SERVIDOR:8000` en el móvil. El contenedor ya incluye Tesseract con español y el lector de
códigos de barras, y se reinicia solo si se reinicia el servidor.

| Para…                                   | Comando                                                                 |
|-----------------------------------------|-------------------------------------------------------------------------|
| Ver los registros (logs)                | `docker compose logs -f`                                                |
| Actualizar tras cambiar el código       | `docker compose up -d --build`                                          |
| Aplicar cambios del `.env`              | `docker compose up -d`                                                  |
| Login de Microsoft (`GRAPH_AUTH=device`) | `docker compose run --rm entradasalida python -m app.login`            |
| Copia de las etiquetas aprendidas       | `docker compose cp entradasalida:/data/plantillas.json ./copia.json`    |
| Restaurar esa copia                     | `docker compose cp ./copia.json entradasalida:/data/plantillas.json` y `docker compose restart` |

Los datos (etiquetas aprendidas, sesión de Microsoft) se guardan en el volumen de Docker `datos`, que se conserva al
actualizar o reiniciar. **No** uses `docker compose down -v`: la `-v` borra ese volumen.

### Sin Docker (Linux)

`apt install tesseract-ocr tesseract-ocr-spa libzbar0`, después `pip install -r requirements.txt` y
`uvicorn app.main:app --host 0.0.0.0 --port 8000`.

---

## 2. Conectar con el Excel de OneDrive / SharePoint

### 2.1 Registrar la app en Microsoft (una sola vez)

Lo hace alguien con acceso de administrador a Microsoft 365:

1. Entra en <https://entra.microsoft.com>, ve a **Aplicaciones > Registros de aplicaciones > Nuevo registro**.
   Ponle de nombre, por ejemplo, *Entradas Salidas Almacén*. Cuenta: *solo este directorio*.
2. Copia el **Id. de aplicación (cliente)** a `GRAPH_CLIENT_ID` y el **Id. de directorio (inquilino)** a `GRAPH_TENANT_ID`.
3. En **Certificados y secretos > Nuevo secreto de cliente**, copia el *Valor* a `GRAPH_CLIENT_SECRET`.
4. En **Permisos de API > Agregar > Microsoft Graph > Permisos de la aplicación**, añade `Files.ReadWrite.All`
   (y `Sites.ReadWrite.All` si el Excel está en SharePoint). Pulsa **Conceder consentimiento de administrador**.

Deja `GRAPH_AUTH=app`.

> **¿No tienes administrador, o es un OneDrive personal?** Usa `GRAPH_AUTH=device`. Al registrar la app, en
> *Autenticación*, activa **"Permitir flujos de clientes públicos"** y añade los permisos **delegados**
> `Files.ReadWrite.All`. No hace falta secreto. Después ejecuta una vez `python -m app.login` y sigue las
> instrucciones (abres una web y metes un código). La sesión se guarda en `.token_cache.json`.

### 2.2 Indicar qué Excel usar

Lo más fácil es abrir el Excel en OneDrive/SharePoint, pulsar **Compartir > Copiar vínculo** y pegar el enlace en
`GRAPH_SHARE_URL`. También se puede indicar la ruta con `GRAPH_FILE_PATH` y `GRAPH_DRIVE_USER`/`GRAPH_SITE_ID`.

### 2.3 Columnas del Excel

La app **lee los encabezados** de tu Excel y rellena cada columna según su nombre:

| Campo      | Encabezados que reconoce                                       |
|------------|----------------------------------------------------------------|
| Fecha      | Fecha, Fecha entrada, Día…                                     |
| Tipo       | Tipo, Movimiento, Entrada/Salida, E/S…                         |
| S/N        | S/N, SN, Nº serie, Número de serie, Serial…                   |
| Modelo     | Modelo, Producto, Nombre, Artículo, Material, Descripción…     |
| Cantidad   | Cantidad, Uds, Unidades                                        |
| Observac.  | Observaciones, Notas, Comentarios                              |

Las columnas que no reconoce (proveedor, ubicación…) se dejan vacías. Si un nombre no se reconoce, indícalo con
`EXCEL_FIELD_HEADERS=sn=Código equipo;modelo=Material`.

* **Recomendado:** convierte los datos en una **Tabla de Excel** (*Insertar > Tabla*) y pon su nombre en
  `EXCEL_TABLE`. Así las filas nuevas heredan formato y fórmulas.
* Sin tabla, se escribe en la primera fila libre de la hoja `EXCEL_SHEET`.
* Si entradas y salidas van en **hojas separadas**, usa `EXCEL_SHEET_ENTRADAS` / `EXCEL_SHEET_SALIDAS`
  (o `EXCEL_TABLE_ENTRADAS` / `EXCEL_TABLE_SALIDAS`).

Con el Excel abierto en Excel Online o en el escritorio con autoguardado, las filas nuevas aparecen al momento.

En la cabecera de la app aparece **"Excel conectado"**. Si mantienes el dedo o el ratón encima, verás qué columna se
rellena con cada dato.

### Probar sin Microsoft 365

Con `EXCEL_BACKEND=local` se escribe en un `.xlsx` del PC (`LOCAL_EXCEL_FILE`). Si no existe, se crea.
Este modo sirve para pruebas: el fichero no puede estar abierto en Excel mientras se guarda.

---

## 3. La app aprende las etiquetas de cada fabricante (gratis)

Cada fabricante pone los datos a su manera ("S/N", "Fabr.-Nr.", "Numéro série", "Typ", el valor en la línea de debajo…).
Por eso la app **aprende**:

1. **Primera vez** que llega una etiqueta de un fabricante: aparece *"Etiqueta nueva"*. Si algún dato no se ha leído
   bien, lo corriges (tocando el texto leído o escribiéndolo) y guardas.
2. Al guardar, la app recuerda **qué palabras identifican esa etiqueta**, **qué texto va delante** del S/N y del
   modelo, **la forma del valor** (p. ej. `99A-99999`) y si el S/N estaba en el código de barras.
3. **Las siguientes veces** aparece *"Etiqueta conocida: NOMBRE"* y los datos se rellenan solos, aunque sean otros
   números de serie y modelos, y tolerando pequeños errores de lectura.

Cada vez que guardas, la etiqueta se refuerza (y si corriges algo, se re-aprende). En *"Etiquetas aprendidas"*, al
final de la pantalla, puedes ver la lista y **olvidar** una que se haya aprendido mal.

Todo se guarda en el PC, en `data/plantillas.json` (ruta configurable con `PLANTILLAS_FILE`). Haz copia de seguridad de
ese fichero de vez en cuando. Todos los móviles comparten lo aprendido.

## 4. Consejos para que lea bien la etiqueta

* La etiqueta debe ocupar la mayor parte de la foto, enfocada y sin reflejos (cuidado con el flash en etiquetas brillantes).
* Da igual si la foto está algo torcida o con el móvil en vertical: la app la endereza sola.
* Si la etiqueta tiene código de barras del S/N, que salga entero en la foto: es la lectura más fiable.
* Siempre puedes corregir a mano antes de guardar.

## 5. Seguridad

* Pon un `APP_PIN` para que solo tu equipo pueda registrar movimientos. El móvil lo pide la primera vez y lo recuerda.
* La app está pensada para la red interna. No la publiques en Internet sin HTTPS ni sin un proxy con autenticación.
* No subas el fichero `.env` a ningún sitio: contiene el secreto de la aplicación. Está en `.gitignore`.

## 6. Desarrollo

```bash
pip install -r requirements.txt pytest python-barcode
pytest
```

| Fichero                | Qué hace                                                       |
|------------------------|----------------------------------------------------------------|
| `app/main.py`          | Servidor web (FastAPI) y API `/api/leer`, `/api/registrar`     |
| `app/ocr.py`           | Preprocesado de la foto, OCR con Tesseract y códigos de barras |
| `app/parser.py`        | Busca el S/N y el modelo en el texto leído                     |
| `app/plantillas.py`    | Aprende y reconoce las etiquetas de cada fabricante            |
| `app/excel/graph.py`   | Escritura en OneDrive/SharePoint (Microsoft Graph)             |
| `app/excel/local.py`   | Escritura en un .xlsx local                                    |
| `app/static/`          | Interfaz para el móvil                                         |
