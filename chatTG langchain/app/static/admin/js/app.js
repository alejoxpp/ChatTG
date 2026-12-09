"use strict";

const API_BASE = "/api/v1/admin";
const KEY_STORAGE = "chattg_admin_key";

const store = {
    key: localStorage.getItem(KEY_STORAGE) || "gn-transito-giron-2026",
    chunkDoc: "",
};

const state = {
    items: {},
    showInactive: {},
    activeFields: [],
    activeKey: null,
    activeId: null,
    isEdit: false,
};

const FILTER_INACTIVE = new Set(["sedes", "canales", "avisos", "pico"]);
const HARD_DELETE = new Set(["sedes", "canales", "avisos", "pico", "tariffs", "chunks"]);

const RESOURCES = {
    calendar: {
        title: "Calendario de Atención",
        basePath: "/calendar",
        listPath: "/calendar",
        idKey: "id",
        columns: [
            ["tipo", "Tipo"],
            ["fecha_inicio", "Inicio"],
            ["fecha_fin", "Fin"],
            ["prioridad", "Prioridad"],
            ["mensaje_publico", "Mensaje"],
        ],
        fields: [
            { name: "tipo", label: "Tipo", type: "select", required: true, default: "cierre_parcial", options: ["cierre_total", "cierre_parcial", "festivo", "horario_especial", "falla_temporal", "regular"] },
            { name: "fecha_inicio", label: "Fecha inicio", type: "datetime-local", required: true },
            { name: "fecha_fin", label: "Fecha fin", type: "datetime-local", required: true },
            { name: "hora_inicio", label: "Hora inicio (HH:MM)", type: "text" },
            { name: "hora_fin", label: "Hora fin (HH:MM)", type: "text" },
            { name: "servicios_afectados", label: "Servicios afectados (separados por coma)", type: "text" },
            { name: "mensaje_publico", label: "Mensaje público", type: "text" },
            { name: "nota_interna", label: "Nota interna", type: "text" },
            { name: "acto_soporte", label: "Acto soporte", type: "text" },
            { name: "prioridad", label: "Prioridad", type: "number", default: 1 },
            { name: "vigente_desde", label: "Vigente desde", type: "datetime-local" },
            { name: "vigente_hasta", label: "Vigente hasta", type: "datetime-local" },
        ],
        canUpdate: true,
        canDelete: true,
    },
    tariffs: {
        title: "Tarifas",
        basePath: "/tariffs",
        listPath: "/tariffs",
        idKey: "id",
        columns: [
            ["vigencia", "Vigencia"],
            ["tipo_vehiculo", "Vehículo"],
            ["tramite", "Trámite"],
            ["concepto", "Concepto"],
            ["valor", "Valor"],
            ["moneda", "Moneda"],
        ],
        fields: [
            { name: "vigencia", label: "Vigencia (año)", type: "number", required: true, default: new Date().getFullYear() + 1 },
            { name: "tipo_vehiculo", label: "Tipo vehículo", type: "select", required: true, default: "AUTO", options: ["AUTO", "MOTO", "MAQ", "SEMI"] },
            { name: "tramite", label: "Trámite", type: "text", required: true },
            { name: "concepto", label: "Concepto", type: "text", required: true },
            { name: "valor", label: "Valor", type: "number", required: true },
            { name: "moneda", label: "Moneda", type: "text", default: "COP" },
            { name: "fuente", label: "Fuente", type: "text" },
            { name: "vigente_hasta", label: "Vigente hasta", type: "datetime-local" },
        ],
        canUpdate: false,
        canDelete: true,
    },
    sedes: {
        title: "Sedes",
        basePath: "/sedes",
        listPath: "/sedes",
        idKey: "id",
        columns: [
            ["nombre", "Nombre"],
            ["direccion", "Dirección"],
            ["telefonos", "Teléfonos"],
            ["correos", "Correos"],
            ["activo", "Activo"],
        ],
        fields: [
            { name: "nombre", label: "Nombre", type: "text", required: true },
            { name: "direccion", label: "Dirección", type: "text" },
            { name: "telefonos", label: "Teléfonos (separados por coma)", type: "text", asList: true },
            { name: "correos", label: "Correos (separados por coma)", type: "text", asList: true },
            { name: "portal_web", label: "Portal web", type: "text" },
            { name: "activo", label: "Activa", type: "checkbox", default: true },
            { name: "vigencia_desde", label: "Vigencia desde", type: "datetime-local", required: true },
            { name: "vigencia_hasta", label: "Vigencia hasta", type: "datetime-local" },
        ],
        canUpdate: true,
        canDelete: true,
    },
    canales: {
        title: "Canales de Atención",
        basePath: "/canales",
        listPath: "/canales",
        idKey: "id",
        columns: [
            ["tipo", "Tipo"],
            ["valor", "Valor"],
            ["activo", "Activo"],
            ["vigencia_desde", "Desde"],
        ],
        fields: [
            { name: "tipo", label: "Tipo", type: "select", required: true, default: "whatsapp", options: ["web", "whatsapp", "telefono", "email", "presencial"] },
            { name: "valor", label: "Valor (URL, número, correo)", type: "text", required: true },
            { name: "activo", label: "Activo", type: "checkbox", default: true },
            { name: "vigencia_desde", label: "Vigencia desde", type: "datetime-local", required: true },
            { name: "vigencia_hasta", label: "Vigencia hasta", type: "datetime-local" },
        ],
        canUpdate: true,
        canDelete: true,
    },
    avisos: {
        title: "Avisos",
        basePath: "/avisos",
        listPath: "/avisos",
        idKey: "id",
        columns: [
            ["titulo", "Título"],
            ["tipo", "Tipo"],
            ["fecha_inicio", "Inicio"],
            ["fecha_fin", "Fin"],
            ["activo", "Activo"],
        ],
        fields: [
            { name: "titulo", label: "Título", type: "text", required: true },
            { name: "contenido", label: "Contenido", type: "textarea", required: true },
            { name: "tipo", label: "Tipo", type: "select", default: "general", options: ["general", "urgente", "informativo"] },
            { name: "fecha_inicio", label: "Fecha inicio", type: "datetime-local", required: true },
            { name: "fecha_fin", label: "Fecha fin", type: "datetime-local", required: true },
            { name: "canales", label: "Canales (separados por coma)", type: "text", asList: true },
            { name: "activo", label: "Activo", type: "checkbox", default: true },
        ],
        canUpdate: true,
        canDelete: true,
    },
    chunks: {
        title: "Editor de Chunks",
        basePath: "/chunks",
        listPath: null,
        idKey: "id",
        columns: [
            ["id", "ID"],
            ["documento_id", "Documento"],
            ["indice", "Índice"],
            ["tipo", "Tipo"],
            ["version", "Versión"],
            ["contenido", "Contenido"],
        ],
        fields: [
            { name: "documento_id", label: "Documento ID", type: "text", required: true },
            { name: "indice", label: "Índice", type: "number", required: true, default: 0 },
            { name: "contenido", label: "Contenido", type: "textarea", required: true },
            { name: "tipo", label: "Tipo", type: "select", default: "texto_legal", options: ["texto_legal", "tabla_tarifa", "preambulo"] },
        ],
        updateFields: [
            { name: "contenido", label: "Contenido", type: "textarea" },
            { name: "editado_en_panel", label: "Editado en panel", type: "checkbox" },
            { name: "version", label: "Versión", type: "number" },
        ],
        canUpdate: true,
        canDelete: true,
    },
    pico: {
        title: "Pico y Placa",
        basePath: "/pico-placa",
        listPath: "/pico-placa",
        idKey: "id",
        columns: [
            ["fecha", "Fecha"],
            ["tipo_vehiculo", "Vehículo"],
            ["digitos", "Dígitos"],
            ["horario_inicio", "Inicio"],
            ["horario_fin", "Fin"],
            ["activo", "Activo"],
        ],
        fields: [
            { name: "fecha", label: "Fecha", type: "datetime-local", required: true },
            { name: "digitos", label: "Dígitos (separados por coma)", type: "text" },
            { name: "tipo_vehiculo", label: "Tipo vehículo", type: "select", default: "AUTO", options: ["todos", "AUTO", "MOTO", "MAQ", "SEMI"] },
            { name: "horario_inicio", label: "Horario inicio (HH:MM)", type: "text" },
            { name: "horario_fin", label: "Horario fin (HH:MM)", type: "text" },
            { name: "regla_oficial", label: "Regla oficial", type: "text" },
            { name: "vigencia_desde", label: "Vigencia desde", type: "datetime-local" },
            { name: "activo", label: "Activa", type: "checkbox", default: true },
        ],
        canUpdate: true,
        canDelete: true,
    },
};

function esc(value) {
    return String(value).replace(/[&<>"']/g, function (c) {
        return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
}

function formatCell(value) {
    if (value === null || value === undefined || value === "") return "-";
    if (Array.isArray(value)) return value.length ? value.join(", ") : "-";
    if (typeof value === "boolean") return value ? "Sí" : "No";
    let s = String(value);
    if (/^\d{4}-\d{2}-\d{2}T/.test(s)) s = s.replace("T", " ").slice(0, 19);
    if (s.length > 70) s = s.slice(0, 70) + "…";
    return s;
}

function toLocalInput(value) {
    if (!value) return "";
    return String(value).slice(0, 16);
}

let toastTimer = null;
function toast(message, kind) {
    const el = document.getElementById("toast");
    el.textContent = message;
    el.className = "toast " + (kind || "ok");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
        el.className = "toast hidden";
    }, 4000);
}

async function api(method, path, body) {
    const headers = { "X-Admin-Key": store.key };
    const options = { method: method, headers: headers };
    if (body !== undefined && body !== null) {
        headers["Content-Type"] = "application/json";
        options.body = JSON.stringify(body);
    }
    const response = await fetch(API_BASE + path, options);
    const text = await response.text();
    let data = null;
    if (text) {
        try {
            data = JSON.parse(text);
        } catch (e) {
            data = text;
        }
    }
    if (!response.ok) {
        let detail = "HTTP " + response.status;
        if (data && data.detail) {
            detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
        }
        throw new Error(detail);
    }
    return data;
}

function buildSections() {
    const container = document.getElementById("sections");
    Object.keys(RESOURCES).forEach(function (key) {
        const res = RESOURCES[key];
        const section = document.createElement("section");
        section.id = "section-" + key;
        section.className = "section";

        const head = document.createElement("div");
        head.className = "section-head";
        head.innerHTML = "<h2>" + esc(res.title) + "</h2>";

        const toolbar = document.createElement("div");
        toolbar.className = "toolbar";
        if (key === "chunks") {
            toolbar.innerHTML =
                '<input id="chunkDoc" type="text" placeholder="Documento ID">' +
                '<button id="chunkLoad" class="btn btn-secondary" type="button">Cargar</button>' +
                '<button class="btn btn-primary" type="button" data-new="' + key + '">+ Nuevo chunk</button>';
        } else {
            const toggle = FILTER_INACTIVE.has(key)
                ? '<label class="toggle"><input type="checkbox" class="show-inactive"' +
                  ' data-key="' + key + '"> Mostrar inactivos</label>'
                : "";
            toolbar.innerHTML = toggle +
                '<button class="btn btn-primary" type="button" data-new="' + key + '">+ Nuevo</button>';
        }
        head.appendChild(toolbar);
        section.appendChild(head);

        const tableWrap = document.createElement("div");
        tableWrap.className = "table-container";
        const headers = res.columns
            .map(function (col) { return "<th>" + esc(col[1]) + "</th>"; })
            .join("");
        tableWrap.innerHTML =
            "<table><thead><tr>" + headers + "<th>Acciones</th></tr></thead>" +
            '<tbody id="tbody-' + key + '"><tr><td colspan="' + (res.columns.length + 1) +
            '" class="empty-state">Sin datos</td></tr></tbody></table>';
        section.appendChild(tableWrap);
        container.appendChild(section);
    });
}

function renderTable(key, items) {
    const res = RESOURCES[key];
    const tbody = document.getElementById("tbody-" + key);
    if (!tbody) return;
    if (!items || !items.length) {
        tbody.innerHTML = '<tr><td colspan="' + (res.columns.length + 1) +
            '" class="empty-state">Sin datos</td></tr>';
        return;
    }
    tbody.innerHTML = "";
    items.forEach(function (item) {
        const tr = document.createElement("tr");
        const id = item[res.idKey];
        let html = "";
        res.columns.forEach(function (col) {
            html += "<td>" + esc(formatCell(item[col[0]])) + "</td>";
        });
        let actions = "";
        if (res.canUpdate) {
            actions += '<button class="btn btn-sm btn-secondary" type="button" data-edit="' +
                key + ":" + id + '">Editar</button>';
        }
        if (res.canDelete) {
            actions += '<button class="btn btn-sm btn-danger" type="button" data-delete="' +
                key + ":" + id + '">Eliminar</button>';
        }
        if (HARD_DELETE.has(key)) {
            actions += '<button class="btn btn-sm btn-danger-outline" type="button" data-hard-delete="' +
                key + ":" + id + '">Borrar BD</button>';
        }
        html += '<td class="actions">' + actions + "</td>";
        tr.innerHTML = html;
        tbody.appendChild(tr);
    });
}

async function loadResource(key) {
    const res = RESOURCES[key];
    if (!res) return;
    const tbody = document.getElementById("tbody-" + key);
    let path = res.listPath;
    if (key === "chunks") {
        if (!store.chunkDoc) {
            tbody.innerHTML = '<tr><td colspan="' + (res.columns.length + 1) +
                '" class="empty-state">Ingresa un Documento ID y pulsa Cargar</td></tr>';
            return;
        }
        path = "/chunks/" + encodeURIComponent(store.chunkDoc);
    } else if (FILTER_INACTIVE.has(key) && !state.showInactive[key]) {
        path = res.listPath + "?activo=true";
    }
    try {
        const data = await api("GET", path);
        const items = (data && (data.items || data.entradas)) || [];
        state.items[key] = items;
        renderTable(key, items);
    } catch (err) {
        tbody.innerHTML = '<tr><td colspan="' + (res.columns.length + 1) +
            '" class="empty-state">Error: ' + esc(err.message) + "</td></tr>";
    }
}

function buildField(field, value) {
    const wrap = document.createElement("div");
    wrap.className = "field";

    const label = document.createElement("label");
    label.textContent = field.label + (field.required ? " *" : "");
    wrap.appendChild(label);

    const initial = value === undefined ? field.default : value;
    let input;

    if (field.type === "select") {
        input = document.createElement("select");
        input.innerHTML = '<option value="">--</option>' +
            field.options.map(function (opt) {
                return '<option value="' + esc(opt) + '">' + esc(opt) + "</option>";
            }).join("");
        if (initial !== undefined && initial !== null) input.value = initial;
    } else if (field.type === "textarea") {
        input = document.createElement("textarea");
        input.rows = 5;
        input.value = initial !== undefined && initial !== null ? initial : "";
    } else if (field.type === "checkbox") {
        input = document.createElement("input");
        input.type = "checkbox";
        input.checked = initial === undefined ? false : !!initial;
    } else {
        input = document.createElement("input");
        input.type = field.type || "text";
        if (field.type === "number") input.step = "any";
        if (field.type === "datetime-local") {
            input.value = toLocalInput(initial);
        } else if (Array.isArray(initial)) {
            input.value = initial.join(", ");
        } else {
            input.value = initial !== undefined && initial !== null ? initial : "";
        }
    }
    input.name = field.name;
    if (field.required) input.required = true;
    wrap.appendChild(input);
    return wrap;
}

function openForm(key, item) {
    const res = RESOURCES[key];
    const isEdit = !!item;
    const fields = isEdit && res.updateFields ? res.updateFields : res.fields;
    const modal = document.getElementById("modal");
    const form = document.getElementById("modalForm");

    document.getElementById("modalTitle").textContent =
        (isEdit ? "Editar" : "Nuevo") + " — " + res.title;

    const container = document.getElementById("modalFields");
    container.innerHTML = "";
    fields.forEach(function (field) {
        container.appendChild(buildField(field, isEdit ? item[field.name] : undefined));
    });

    state.activeKey = key;
    state.activeId = isEdit ? item[res.idKey] : null;
    state.activeFields = fields;
    state.isEdit = isEdit;

    modal.classList.remove("hidden");
}

function closeModal() {
    document.getElementById("modal").classList.add("hidden");
    document.getElementById("modalFields").innerHTML = "";
}

function buildPayload(fields) {
    const form = document.getElementById("modalForm");
    const payload = {};
    fields.forEach(function (field) {
        const el = form.elements[field.name];
        if (!el) return;
        let value;
        if (field.type === "checkbox") {
            value = el.checked;
        } else {
            value = el.value;
        }
        if (field.asList) {
            payload[field.name] = value
                ? value.split(",").map(function (s) { return s.trim(); }).filter(Boolean)
                : [];
        } else if (field.type === "number") {
            payload[field.name] = value === "" ? null : Number(value);
        } else if (field.type === "datetime-local") {
            payload[field.name] = value ? value : null;
        } else if (field.type === "checkbox") {
            payload[field.name] = value;
        } else {
            payload[field.name] = value === "" ? null : value;
        }
    });
    return payload;
}

async function onFormSubmit(event) {
    event.preventDefault();
    const key = state.activeKey;
    const res = RESOURCES[key];
    const payload = buildPayload(state.activeFields);
    try {
        if (state.isEdit) {
            await api("PUT", res.basePath + "/" + state.activeId, payload);
        } else {
            await api("POST", res.basePath, payload);
        }
        const wasEdit = state.isEdit;
        closeModal();
        toast((wasEdit ? "Actualizado" : "Creado") + " correctamente");
        if (key === "chunks" && !store.chunkDoc && payload.documento_id) {
            store.chunkDoc = payload.documento_id;
            const docInput = document.getElementById("chunkDoc");
            if (docInput) docInput.value = store.chunkDoc;
        }
        await loadResource(key);
    } catch (err) {
        toast("Error: " + err.message, "error");
    }
}

async function removeItem(key, id) {
    if (!window.confirm("¿Eliminar/desactivar el registro " + id + "?")) return;
    try {
        await api("DELETE", RESOURCES[key].basePath + "/" + id);
        toast("Registro eliminado/desactivado");
        await loadResource(key);
    } catch (err) {
        toast("Error: " + err.message, "error");
    }
}

async function hardRemoveItem(key, id) {
    const res = RESOURCES[key];
    const msg = "\u26a0 Esto eliminar\u00e1 DEFINITIVAMENTE el registro " + id +
        " de la base de datos y no se puede deshacer.\n\n\u00bfContinuar?";
    if (!window.confirm(msg)) return;
    try {
        await api("DELETE", res.basePath + "/" + id + "?hard=true");
        toast("Registro borrado definitivamente de la BD");
        await loadResource(key);
    } catch (err) {
        toast("Error: " + err.message, "error");
    }
}

async function loadAudit() {
    const tbody = document.getElementById("tbody-audit");
    try {
        const data = await api("GET", "/audit-log?limit=100");
        const entries = (data && data.entradas) || [];
        if (!entries.length) {
            tbody.innerHTML = '<tr><td colspan="5" class="empty-state">Sin datos</td></tr>';
            return;
        }
        tbody.innerHTML = "";
        entries.forEach(function (item) {
            const tr = document.createElement("tr");
            tr.innerHTML =
                "<td>" + esc(formatCell(item.accion)) + "</td>" +
                "<td>" + esc(formatCell(item.entidad)) + "</td>" +
                "<td>" + esc(formatCell(item.entidad_id)) + "</td>" +
                "<td>" + esc(formatCell(item.usuario_id)) + "</td>" +
                "<td>" + esc(formatCell(item.fecha)) + "</td>";
            tbody.appendChild(tr);
        });
    } catch (err) {
        tbody.innerHTML = '<tr><td colspan="5" class="empty-state">Error: ' +
            esc(err.message) + "</td></tr>";
    }
}

async function loadDashboard() {
    try {
        const verify = await api("GET", "/auth/verify");
        document.getElementById("userBadge").textContent =
            verify.email + " (" + verify.rol + ")";
        document.getElementById("statStatus").textContent = "Conectado";

        const audit = await api("GET", "/audit-log?limit=1");
        document.getElementById("statAudit").textContent =
            audit && audit.total !== undefined ? audit.total : "-";

        try {
            const users = await api("GET", "/users");
            document.getElementById("statUsers").textContent =
                (users.users || []).length;
        } catch (e) {
            document.getElementById("statUsers").textContent = "-";
        }
    } catch (err) {
        document.getElementById("statStatus").textContent = "Sin conexión";
        document.getElementById("userBadge").textContent = "Sin conectar";
        toast("No se pudo autenticar: " + err.message, "error");
    }
}

function showSection(sectionId) {
    document.querySelectorAll(".section").forEach(function (s) {
        s.classList.remove("active");
    });
    document.querySelectorAll(".nav-link").forEach(function (n) {
        n.classList.remove("active");
    });
    const section = document.getElementById("section-" + sectionId);
    if (section) section.classList.add("active");
    const link = document.querySelector('[data-section="' + sectionId + '"]');
    if (link) link.classList.add("active");
}

async function connect() {
    const input = document.getElementById("apiKey");
    store.key = input.value.trim() || store.key;
    localStorage.setItem(KEY_STORAGE, store.key);
    await loadDashboard();
}

document.addEventListener("click", function (event) {
    const newBtn = event.target.closest("[data-new]");
    if (newBtn) {
        openForm(newBtn.getAttribute("data-new"), null);
        return;
    }
    const editBtn = event.target.closest("[data-edit]");
    if (editBtn) {
        const parts = editBtn.getAttribute("data-edit").split(":");
        const key = parts[0];
        const id = Number(parts[1]);
        const item = (state.items[key] || []).find(function (x) {
            return Number(x[RESOURCES[key].idKey]) === id;
        });
        if (item) openForm(key, item);
        return;
    }
    const delBtn = event.target.closest("[data-delete]");
    if (delBtn) {
        const parts = delBtn.getAttribute("data-delete").split(":");
        removeItem(parts[0], Number(parts[1]));
        return;
    }
    const hardDelBtn = event.target.closest("[data-hard-delete]");
    if (hardDelBtn) {
        const parts = hardDelBtn.getAttribute("data-hard-delete").split(":");
        hardRemoveItem(parts[0], Number(parts[1]));
        return;
    }
    const chunkLoad = event.target.closest("#chunkLoad");
    if (chunkLoad) {
        const docInput = document.getElementById("chunkDoc");
        store.chunkDoc = docInput ? docInput.value.trim() : "";
        loadResource("chunks");
        return;
    }
});

document.addEventListener("change", function (event) {
    const box = event.target.closest(".show-inactive");
    if (!box) return;
    const key = box.getAttribute("data-key");
    state.showInactive[key] = box.checked;
    loadResource(key);
});

document.querySelectorAll(".nav-link").forEach(function (link) {
    link.addEventListener("click", function (event) {
        event.preventDefault();
        const section = link.getAttribute("data-section");
        showSection(section);
        if (section === "dashboard") {
            loadDashboard();
        } else if (section === "audit") {
            loadAudit();
        } else {
            loadResource(section);
        }
    });
});

document.getElementById("connectBtn").addEventListener("click", connect);
document.getElementById("modalClose").addEventListener("click", closeModal);
document.getElementById("modalCancel").addEventListener("click", closeModal);
document.getElementById("modalForm").addEventListener("submit", onFormSubmit);
document.getElementById("reloadAudit").addEventListener("click", loadAudit);

buildSections();
document.getElementById("apiKey").value = store.key;
loadDashboard();
