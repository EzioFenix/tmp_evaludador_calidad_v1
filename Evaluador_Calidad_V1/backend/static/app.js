"use strict";

const MENSAJES = {
  LOW_DPI: "Resolución menor a 200 ppp: reescanea a 200–300 ppp.",
  UNDEREXPOSED: "Imagen muy oscura (subexpuesta).",
  OVEREXPOSED: "Imagen muy clara: el papel o el trazo se queman.",
  LOW_CONTRAST: "Poco contraste entre texto y fondo.",
  BLURRY_TEXT: "Texto borroso o desenfocado.",
  CLIPPED_MARGIN: "El contenido toca el borde: puede haber texto cortado.",
  DARK_BORDER: "Sombra o borde oscuro en la orilla.",
  HEAVY_SKEW: "Página inclinada.",
  INK_FAINT: "Tinta muy tenue.",
  INK_HEAVY: "Exceso de tinta o manchas.",
  NOISY: "Ruido o motas en el fondo.",
  BLANK_PAGE: "Página en blanco.",
  BLACK_PAGE: "Página completamente negra.",
};
const NOMBRE_NOTA = { resolucion: "Resolución", exposicion: "Exposición", nitidez: "Nitidez",
                      encuadre: "Encuadre", inclinacion: "Inclinación", tinta: "Tinta y ruido" };
const ESTADOS = { ok: "OK", warning: "Aviso", reject: "Rechazar", na: "N/A", blank: "En blanco", pendiente: "…" };
const PERMITIDAS = /\.(pdf|docx|xlsx|png|jpe?g|tiff?|webp|bmp|gif)$/i;
const SIMULTANEOS = 2;

const $ = (s) => document.querySelector(s);
const filas = [];            // {archivo, resultado, error, fila, detalle}
let filtro = "todos";
let hechos = 0;

fetch("/api/info").then((r) => r.json()).then((i) => {
  $("#limites").textContent =
    `Hasta ${i.max_mb} MB y ${i.max_paginas} páginas por archivo · mínimo ${i.dpi_minimo} ppp · ≥${i.umbral_ok}% OK · ${i.umbral_aviso}–${i.umbral_ok - 1} aviso · <${i.umbral_aviso}% rechazar. La calificación del documento es la de su peor página.`;
}).catch(() => {});

// ---------- entrada de archivos ----------
const zona = $("#zona");
$("#entrada").addEventListener("change", (e) => { agregar([...e.target.files]); e.target.value = ""; });
["dragenter", "dragover"].forEach((n) => zona.addEventListener(n, (e) => { e.preventDefault(); zona.classList.add("sobre"); }));
["dragleave", "drop"].forEach((n) => zona.addEventListener(n, (e) => { e.preventDefault(); zona.classList.remove("sobre"); }));
zona.addEventListener("drop", async (e) => {
  const items = [...e.dataTransfer.items].map((i) => i.webkitGetAsEntry && i.webkitGetAsEntry());
  const archivos = [];
  for (const it of items) if (it) await recorrer(it, archivos);
  agregar(archivos.length ? archivos : [...e.dataTransfer.files]);
});

async function recorrer(entrada, salida) {
  if (entrada.isFile) {
    salida.push(await new Promise((ok, mal) => entrada.file(ok, mal)));
  } else if (entrada.isDirectory) {
    const lector = entrada.createReader();
    for (;;) {   // readEntries devuelve por lotes hasta vaciarse
      const lote = await new Promise((ok, mal) => lector.readEntries(ok, mal));
      if (!lote.length) break;
      for (const hijo of lote) await recorrer(hijo, salida);
    }
  }
}

// ---------- cola ----------
let cola = [];
let activos = 0;

function agregar(archivos) {
  const validos = archivos.filter((f) => PERMITIDAS.test(f.name));
  for (const archivo of validos) {
    const fila = { archivo, resultado: null, error: null };
    filas.push(fila);
    cola.push(fila);
  }
  if (!validos.length) return;
  $("#resumen").hidden = false;
  $("#tabla").hidden = false;
  pintar();
  avanzar();
}

function avanzar() {
  while (activos < SIMULTANEOS && cola.length) {
    const fila = cola.shift();
    activos++;
    evaluar(fila).finally(() => { activos--; hechos++; avanzar(); actualizarResumen(); });
  }
}

async function evaluar(fila) {
  const cuerpo = new FormData();
  cuerpo.append("archivo", fila.archivo, fila.archivo.name);
  try {
    const r = await fetch("/api/evaluar", { method: "POST", body: cuerpo });
    const json = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(json.detail || `Error ${r.status}`);
    fila.resultado = json;
  } catch (e) {
    fila.error = e.message || String(e);
  }
  pintar();
}

// ---------- pintado ----------
const estadoDe = (f) => (f.error ? "reject" : f.resultado ? f.resultado.estado : "pendiente");
const html = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const codigos = (lista) => lista.map((c) => `<span class="codigo" title="${html(MENSAJES[c] || c)}">${c}</span>`).join("");
const color = (n) => (n >= 0.8 ? "var(--ok)" : n >= 0.5 ? "var(--aviso)" : "var(--malo)");

function actualizarResumen() {
  const total = filas.length;
  $("#avance").style.width = `${total ? (100 * hechos) / total : 0}%`;
  const cuenta = (e) => filas.filter((f) => estadoDe(f) === e).length;
  $("#conteo").textContent = `${hechos}/${total} evaluados · ${cuenta("ok")} OK · ${cuenta("warning")} con aviso · ${cuenta("reject")} rechazados · ${cuenta("na")} N/A`;
}

function pintar() {
  actualizarResumen();
  const orden = { reject: 0, warning: 1, ok: 2, blank: 3, na: 4, pendiente: 5 };
  const visibles = filas
    .filter((f) => filtro === "todos" || estadoDe(f) === filtro)
    .sort((a, b) => orden[estadoDe(a)] - orden[estadoDe(b)] ||
      ((a.resultado?.puntaje ?? 101) - (b.resultado?.puntaje ?? 101)));
  const abiertas = new Set(filas.filter((f) => f.abierta).map((f) => f));
  const cuerpo = $("#tabla tbody");
  cuerpo.replaceChildren();
  for (const f of visibles) {
    const e = estadoDe(f);
    const r = f.resultado;
    const tr = document.createElement("tr");
    tr.className = "doc";
    tr.innerHTML = `
      <td class="nombre" title="${html(f.archivo.name)}">${html(f.archivo.webkitRelativePath || f.archivo.name)}</td>
      <td>${r ? r.paginas : ""}</td>
      <td>${r && r.puntaje != null ? `<span class="nota ${e}">${Math.round(r.puntaje)}%</span>` : "–"}</td>
      <td><span class="nota ${e}">${ESTADOS[e]}</span></td>
      <td>${f.error ? `<span class="error">${html(f.error)}</span>` : r ? codigos(r.problemas || []) : ""}</td>
      <td>${r ? (abiertas.has(f) ? "▾" : "▸") : ""}</td>`;
    cuerpo.append(tr);
    if (r) {
      tr.addEventListener("click", () => { f.abierta = !f.abierta; pintar(); });
      if (f.abierta) cuerpo.append(detalle(r));
    }
  }
}

function detalle(r) {
  const tr = document.createElement("tr");
  tr.className = "detalle";
  const avisos = (r.avisos || []).map((a) => `<p class="avisos">⚠ ${html(a)}</p>`).join("");
  const paginas = (r.paginas_detalle || []).map((p) => {
    const e = p.estado;
    const mensajes = (p.problemas || []).map((c) => `<li>${html(MENSAJES[c] || c)} <small>(${c})</small></li>`).join("");
    const barras = Object.entries(p.notas || {}).map(([k, n]) => n == null ? "" :
      `<div class="metrica"><span>${NOMBRE_NOTA[k] || k}</span><span class="b"><i style="width:${Math.round(n * 100)}%;background:${color(n)}"></i></span><span>${n.toFixed(2)}</span></div>`).join("");
    const v = p.valores || {};
    const valores = Object.entries(v).map(([k, x]) => `${k}: ${x}`).join(" · ");
    const tipo = p.tipo === "digital" ? "Digital (no es un escaneo)" : p.tipo === "vacia" ? "Vacía" : `${p.modo}${p.dpi ? ` · ${Math.round(p.dpi)} ppp${p.dpi_estimado ? " (estimados)" : ""}` : ""}`;
    return `<div class="pagina">
      ${p.miniatura ? `<img alt="Página ${p.pagina}" src="${p.miniatura}">` : ""}
      <div class="cuerpo">
        <strong>Página ${p.pagina}</strong> ${p.puntaje != null ? `<span class="nota ${e}">${Math.round(p.puntaje)}%</span>` : `<span class="nota ${e}">${ESTADOS[e] || e}</span>`}
        <span class="suave"> ${html(tipo)} · ${p.ms} ms</span>
        ${mensajes ? `<ul class="mensajes">${mensajes}</ul>` : ""}
        <div class="metricas">${barras}</div>
        ${valores ? `<div class="valores">${html(valores)}</div>` : ""}
      </div></div>`;
  }).join("");
  tr.innerHTML = `<td colspan="6">${avisos}${paginas}</td>`;
  return tr;
}

// ---------- filtros, CSV, limpiar ----------
document.querySelectorAll(".filtros button").forEach((b) => b.addEventListener("click", () => {
  filtro = b.dataset.f;
  document.querySelectorAll(".filtros button").forEach((x) => x.classList.toggle("activo", x === b));
  pintar();
}));

$("#limpiar").addEventListener("click", () => {
  cola = []; filas.length = 0; hechos = 0;
  $("#resumen").hidden = true; $("#tabla").hidden = true;
  pintar();
});

$("#csv").addEventListener("click", () => {
  const celda = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const columnas = ["archivo", "pagina", "estado_documento", "puntaje_documento", "estado_pagina", "puntaje_pagina",
                    "modo", "dpi", "problemas", "resolucion", "exposicion", "nitidez", "encuadre", "inclinacion", "tinta",
                    "papel_p95", "contraste", "nitidez_cruda", "tinta_borde_max", "sombra_borde_min", "angulo", "densidad_tinta", "ruido"];
  const lineas = [columnas.join(",")];
  for (const f of filas) {
    const r = f.resultado;
    if (!r) { lineas.push([f.archivo.name, "", f.error ? "error" : "", "", "", "", "", "", f.error || ""].map(celda).join(",")); continue; }
    for (const p of r.paginas_detalle.length ? r.paginas_detalle : [{}]) {
      const n = p.notas || {}, v = p.valores || {};
      lineas.push([r.archivo, p.pagina, r.estado, r.puntaje, p.estado, p.puntaje, p.modo, p.dpi, (p.problemas || []).join(" "),
        n.resolucion, n.exposicion, n.nitidez, n.encuadre, n.inclinacion, n.tinta,
        v.papel_p95, v.contraste, v.nitidez, v.tinta_borde_max, v.sombra_borde_min, v.angulo, v.densidad_tinta, v.ruido].map(celda).join(","));
    }
  }
  const enlace = document.createElement("a");
  enlace.href = URL.createObjectURL(new Blob(["﻿" + lineas.join("\r\n")], { type: "text/csv;charset=utf-8" }));
  enlace.download = "calidad_escaneos.csv";
  enlace.click();
  URL.revokeObjectURL(enlace.href);
});
