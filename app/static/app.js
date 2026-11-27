(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* sin almacenamiento */ } },
  };

  let tipo = store.get("tipo", "entrada");
  let pin = store.get("pin", "");
  let campoActivo = "sn";
  let ultimaLectura = { lineas: [], codigos: [] };

  // ---------- utilidades ----------
  const hoy = () => {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  };

  function mensaje(texto, clase) {
    const m = $("mensaje");
    m.textContent = texto;
    m.className = "mensaje " + clase;
    m.hidden = false;
    if (clase === "ok") setTimeout(() => { m.hidden = true; }, 4000);
  }

  async function api(url, opts = {}) {
    opts.headers = Object.assign({}, opts.headers, { "X-App-Pin": pin });
    const r = await fetch(url, opts);
    if (r.status === 401) {
      const nuevo = prompt("Introduce el PIN de la aplicación:");
      if (nuevo !== null) { pin = nuevo.trim(); store.set("pin", pin); return api(url, opts); }
    }
    let data = {};
    try { data = await r.json(); } catch { /* sin cuerpo */ }
    if (!r.ok) {
      let detalle = data.detail;
      if (Array.isArray(detalle)) detalle = detalle.map((d) => d.msg).join("; ");
      throw new Error(detalle || `Error ${r.status}`);
    }
    return data;
  }

  // ---------- tipo entrada/salida ----------
  function pintarTipo() {
    document.querySelectorAll(".tipo-btn").forEach((b) => {
      const on = b.dataset.tipo === tipo;
      b.classList.toggle("activo", on);
      b.setAttribute("aria-pressed", on);
    });
    const g = $("guardar");
    g.textContent = `✔ Guardar ${tipo.toUpperCase()} en Excel`;
    g.classList.toggle("salida", tipo === "salida");
  }
  document.querySelectorAll(".tipo-btn").forEach((b) =>
    b.addEventListener("click", () => { tipo = b.dataset.tipo; store.set("tipo", tipo); pintarTipo(); }));

  // ---------- foto ----------
  async function reducir(file) {
    // Reduce la foto en el móvil antes de enviarla (más rápido con mala cobertura)
    try {
      const bmp = await createImageBitmap(file, { imageOrientation: "from-image" });
      const max = 2400;
      const escala = Math.min(1, max / Math.max(bmp.width, bmp.height));
      const c = document.createElement("canvas");
      c.width = Math.round(bmp.width * escala);
      c.height = Math.round(bmp.height * escala);
      c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
      return await new Promise((res) => c.toBlob((b) => res(b || file), "image/jpeg", 0.92));
    } catch {
      return file;
    }
  }

  function rellenarLista(id, valores) {
    const dl = $(id);
    dl.replaceChildren(...valores.map((v) => { const o = document.createElement("option"); o.value = v; return o; }));
  }

  function mostrarLineas(lineas, codigos) {
    const box = $("lineas");
    const botones = [];
    for (const c of codigos) botones.push([c, true]);
    for (const l of lineas) botones.push([l, false]);
    box.replaceChildren(...botones.map(([texto, esCodigo]) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = (esCodigo ? "▥ " : "") + texto;
      b.title = texto;
      if (esCodigo) b.classList.add("codigo");
      b.addEventListener("click", () => {
        // "Modelo: X100" -> "X100" (quita la etiqueta delante de los dos puntos)
        const m = !esCodigo && texto.match(/^[^:]{1,25}:\s*(.+)$/);
        const i = $(campoActivo);
        i.value = m ? m[1] : texto;
        i.focus();
      });
      return b;
    }));
    $("lineas-box").hidden = botones.length === 0;
  }

  $("foto").addEventListener("change", async (e) => {
    const file = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!file) return;
    $("mensaje").hidden = true;
    $("preview-img").src = URL.createObjectURL(file);
    $("preview").hidden = false;
    $("leyendo").hidden = false;
    try {
      const fd = new FormData();
      fd.append("foto", await reducir(file), "etiqueta.jpg");
      const d = await api("/api/leer", { method: "POST", body: fd });
      for (const [campo, valor] of [["sn", d.sn], ["modelo", d.modelo]]) {
        $(campo).value = valor || "";
        $(campo).classList.toggle("leido", !!valor);
      }
      ultimaLectura = { lineas: d.lineas || [], codigos: d.codigos || [] };
      $("plantilla").textContent = d.plantilla ? `Etiqueta conocida: ${d.plantilla}` : "Etiqueta nueva: revisa los datos y la app la aprenderá al guardar";
      $("plantilla").className = "plantilla " + (d.plantilla ? "conocida" : "nueva");
      $("plantilla").hidden = false;
      rellenarLista("sn-lista", d.sn_candidatos || []);
      rellenarLista("modelo-lista", d.modelo_candidatos || []);
      mostrarLineas(d.lineas || [], d.codigos || []);
      if (d.plantilla) {
        // nada: los datos vienen de una etiqueta ya aprendida
      } else if (!d.sn && !d.modelo) {
        mensaje("No se ha reconocido el S/N ni el modelo. Toca los textos leídos o escríbelos a mano.", "error");
      } else if (!d.sn || !d.modelo) {
        mensaje(`Falta ${!d.sn ? "el S/N" : "el modelo"}: revísalo antes de guardar.`, "error");
      }
    } catch (err) {
      mensaje("Error leyendo la etiqueta: " + err.message, "error");
    } finally {
      $("leyendo").hidden = true;
    }
  });

  ["sn", "modelo", "cantidad", "observaciones"].forEach((id) =>
    $(id).addEventListener("focus", () => { campoActivo = id; }));

  // ---------- guardar ----------
  function pintarHistorial() {
    const h = store.get("historial", []);
    $("historial-box").hidden = h.length === 0;
    $("historial").replaceChildren(...h.map((r) => {
      const li = document.createElement("li");
      const t = document.createElement("span");
      t.className = "t-" + r.tipo;
      t.textContent = r.tipo.toUpperCase();
      li.append(t, ` · ${r.fecha.split("-").reverse().join("/")} · S/N ${r.sn || "—"} · ${r.modelo || "—"}`);
      return li;
    }));
  }

  $("form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const datos = {
      tipo,
      fecha: $("fecha").value,
      sn: $("sn").value.trim(),
      modelo: $("modelo").value.trim(),
      cantidad: $("cantidad").value.trim(),
      observaciones: $("observaciones").value.trim(),
      lineas: ultimaLectura.lineas,
      codigos: ultimaLectura.codigos,
    };
    if (!datos.sn && !datos.modelo) { mensaje("Escribe al menos el S/N o el modelo.", "error"); return; }
    const g = $("guardar");
    g.disabled = true;
    try {
      const res = await api("/api/registrar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(datos),
      });
      mensaje(`✔ ${tipo === "entrada" ? "Entrada" : "Salida"} guardada: ${datos.sn || datos.modelo}` +
        (res.plantilla ? ` · etiqueta "${res.plantilla}" aprendida` : ""), "ok");
      const h = store.get("historial", []);
      h.unshift({ tipo: datos.tipo, fecha: datos.fecha, sn: datos.sn, modelo: datos.modelo });
      store.set("historial", h.slice(0, 15));
      pintarHistorial();
      // Preparar el siguiente registro
      for (const id of ["sn", "modelo", "cantidad", "observaciones"]) { $(id).value = ""; $(id).classList.remove("leido"); }
      $("preview").hidden = true;
      $("lineas-box").hidden = true;
      $("plantilla").hidden = true;
      ultimaLectura = { lineas: [], codigos: [] };
      campoActivo = "sn";
      if (res.plantilla) cargarPlantillas();
    } catch (err) {
      mensaje("No se ha guardado: " + err.message, "error");
    } finally {
      g.disabled = false;
    }
  });

  // ---------- inicio ----------
  async function comprobarEstado() {
    const el = $("estado");
    try {
      const d = await api("/api/estado");
      el.textContent = d.ok ? "Excel conectado" : "Sin conexión al Excel";
      el.className = "estado " + (d.ok ? "ok" : "mal");
      el.title = d.ok ? "Columnas: " + d.columnas.map((c) => `${c.encabezado} → ${c.campo || "(vacía)"}`).join(", ") : d.error;
      if (!d.ok) mensaje("Excel: " + d.error, "error");
    } catch (err) {
      el.textContent = "Sin conexión";
      el.className = "estado mal";
      el.title = err.message;
    }
  }

  // ---------- etiquetas aprendidas ----------
  async function cargarPlantillas() {
    try {
      const lista = await api("/api/plantillas");
      $("plantillas-box").hidden = lista.length === 0;
      $("plantillas-n").textContent = lista.length;
      $("plantillas").replaceChildren(...lista.map((p) => {
        const li = document.createElement("li");
        const x = document.createElement("button");
        x.type = "button";
        x.textContent = "Olvidar";
        x.addEventListener("click", async () => {
          if (!confirm(`¿Olvidar la etiqueta "${p.nombre}"?`)) return;
          try { await api("/api/plantillas/" + encodeURIComponent(p.nombre), { method: "DELETE" }); } catch (e) { mensaje(e.message, "error"); }
          cargarPlantillas();
        });
        li.append(`${p.nombre} · ${p.usos} uso${p.usos === 1 ? "" : "s"} `, x);
        return li;
      }));
    } catch { /* sin conexión */ }
  }

  $("fecha").value = hoy();
  cargarPlantillas();
  pintarTipo();
  pintarHistorial();
  comprobarEstado();
})();
