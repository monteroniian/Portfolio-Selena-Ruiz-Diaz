#!/usr/bin/env python3
"""
Servidor local unificado para el Portfolio de Selena Ruiz Diaz y Bazar Milonga.

- Portfolio:        http://127.0.0.1:8080/
- Bazar Milonga:    http://127.0.0.1:8080/bazar-milonga/
- Docs Bazar:       http://127.0.0.1:8080/bazar-milonga-docs/

Implementa el mismo endpoint REST que Sistema/Web/api.php usando sqlite3 de Python,
por lo que no requiere XAMPP ni PHP instalados.
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import sqlite3
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

BASE_DIR = Path(__file__).resolve().parent
PORTFOLIO_DIR = BASE_DIR / "mi portfolioo"
BAZAR_WEB_DIR = BASE_DIR / "Bazar-Milonga" / "Sistema" / "Web"
BAZAR_DOCS_DIR = BASE_DIR / "Bazar-Milonga" / "Documentación"
DB_PATH = BASE_DIR / "Bazar-Milonga" / "Sistema" / "App" / "milonga_datos.db"

SAFE_IMAGE_RE = re.compile(r"^uploads/[A-Za-z0-9._-]+$")


def init_db() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS productos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL,
            categoria TEXT,
            stock INTEGER NOT NULL DEFAULT 0 CHECK (stock >= 0),
            precio_compra REAL,
            precio_venta REAL NOT NULL DEFAULT 0,
            imagen TEXT,
            descripcion TEXT
        )
        """
    )
    cols = {row[1] for row in conn.execute("PRAGMA table_info(productos)").fetchall()}
    if "imagen" not in cols:
        conn.execute("ALTER TABLE productos ADD COLUMN imagen TEXT")
    if "descripcion" not in cols:
        conn.execute("ALTER TABLE productos ADD COLUMN descripcion TEXT")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS pedidos_web (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            cliente TEXT NOT NULL,
            telefono TEXT NOT NULL,
            entrega TEXT NOT NULL,
            comentario TEXT,
            total REAL NOT NULL,
            estado TEXT NOT NULL DEFAULT 'Pendiente de coordinación'
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS pedido_web_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pedido_id INTEGER NOT NULL REFERENCES pedidos_web(id),
            producto_id INTEGER NOT NULL REFERENCES productos(id),
            nombre_producto TEXT NOT NULL,
            cantidad INTEGER NOT NULL CHECK (cantidad > 0),
            precio_unitario REAL NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS movimientos_stock (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            producto_id INTEGER REFERENCES productos(id),
            fecha TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            tipo TEXT NOT NULL,
            cantidad INTEGER NOT NULL,
            stock_resultante INTEGER,
            detalle TEXT
        )
        """
    )

    # Si la base está vacía, cargamos productos de muestra con las imágenes reales de uploads/
    count = conn.execute("SELECT COUNT(*) FROM productos").fetchone()[0]
    if count == 0:
        sample_products = [
            (
                "Vincha de Tela Estampada",
                "Accesorios",
                14,
                2200.0,
                4500.0,
                "uploads/vincha.jpe",
                "Vincha acolchada cómoda para uso diario y rutina de skincare.",
            ),
            (
                "Set Skincare Hidratante Diario",
                "Skincare",
                8,
                6500.0,
                12500.0,
                "uploads/1-382d9133321a4b16906fa790d26a94d3.jpg",
                "Rutina facial suave con limpieza e hidratación para todo tipo de piel.",
            ),
            (
                "Kit Maquillaje Esencial Milonga",
                "Maquillaje",
                6,
                7800.0,
                14900.0,
                "uploads/1-7916cf6b0583493fbe2eb43bd20bf0a8.jpg",
                "Selección de esenciales de maquillaje con acabado natural y duradero.",
            ),
            (
                "Organizador Acrílico para Tocador",
                "Accesorios",
                10,
                5200.0,
                9800.0,
                None,
                "Organizador compacto con divisiones para brochas, labiales y cremas.",
            ),
            (
                "Sérum Facial Vitamina C 30ml",
                "Skincare",
                12,
                5900.0,
                11200.0,
                None,
                "Sérum iluminador de rápida absorción para uso matutino.",
            ),
            (
                "Brillo Labial Hidratante Gloss",
                "Maquillaje",
                18,
                2800.0,
                5400.0,
                None,
                "Brillo labial efecto espejo con aroma suave y textura liviana.",
            ),
        ]
        conn.executemany(
            """
            INSERT INTO productos (nombre, categoria, stock, precio_compra, precio_venta, imagen, descripcion)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            sample_products,
        )
        conn.commit()
    return conn


class PortfolioHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        sys.stdout.write(f"[{self.log_date_time_string()}] {format % args}\n")
        sys.stdout.flush()

    def send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def serve_file(self, root: Path, rel_path: str) -> None:
        rel_clean = unquote(rel_path).lstrip("/")
        if rel_clean == "" or rel_clean.endswith("/"):
            rel_clean = (rel_clean + "index.html").lstrip("/")

        target = (root / rel_clean).resolve()
        try:
            target.relative_to(root.resolve())
        except ValueError:
            self.send_error(HTTPStatus.FORBIDDEN, "Acceso denegado")
            return

        if target.is_dir():
            index_file = target / "index.html"
            if index_file.is_file():
                target = index_file
            else:
                self.send_error(HTTPStatus.NOT_FOUND, "Archivo no encontrado")
                return

        if not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Archivo no encontrado")
            return

        ctype, _ = mimetypes.guess_type(str(target))
        if not ctype:
            ctype = "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype = f"{ctype}; charset=utf-8"

        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if target.suffix.lower() in (".json", ".html"):
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def handle_bazar_api_get(self, query: dict[str, list[str]]) -> None:
        action = (query.get("action") or [""])[0]
        if action != "products":
            self.send_json(404, {"error": "Ruta no encontrada."})
            return

        conn = init_db()
        try:
            rows = conn.execute(
                "SELECT id, nombre, categoria, stock, precio_venta, imagen, descripcion "
                "FROM productos WHERE precio_venta > 0 ORDER BY nombre"
            ).fetchall()
            products = []
            for row in rows:
                item = dict(row)
                img = item.get("imagen") or ""
                if isinstance(img, str) and SAFE_IMAGE_RE.match(img) and (BAZAR_WEB_DIR / img).is_file():
                    item["imagen"] = img
                else:
                    item["imagen"] = None
                products.append(item)
            self.send_json(200, {"products": products})
        finally:
            conn.close()

    def handle_bazar_api_post(self, query: dict[str, list[str]]) -> None:
        action = (query.get("action") or [""])[0]
        if action != "orders":
            self.send_json(404, {"error": "Ruta no encontrada."})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8") if length > 0 else ""
            data = json.loads(raw)
        except Exception:
            self.send_json(422, {"error": "El formato de la solicitud no es válido."})
            return

        if not isinstance(data, dict):
            self.send_json(422, {"error": "Revisá tus datos y los productos del pedido."})
            return

        name = data.get("nombre")
        phone = data.get("telefono")
        delivery = data.get("entrega")
        comment = data.get("comentario", "")
        items = data.get("items")

        if not all(isinstance(v, str) for v in (name, phone, delivery, comment)):
            self.send_json(422, {"error": "Revisá tus datos y los productos del pedido."})
            return

        name, phone, delivery, comment = name.strip(), phone.strip(), delivery.strip(), comment.strip()
        if (
            not name or len(name) > 300
            or not phone or len(phone) > 120
            or not delivery or len(delivery) > 200
            or len(comment) > 1000
            or not isinstance(items, list)
            or not (1 <= len(items) <= 50)
        ):
            self.send_json(422, {"error": "Revisá tus datos y los productos del pedido."})
            return

        quantities: dict[int, int] = {}
        for item in items:
            if not isinstance(item, dict):
                self.send_json(422, {"error": "Hay un artículo inválido en el pedido."})
                return
            try:
                pid = int(item.get("id"))
                qty = int(item.get("cantidad"))
            except (TypeError, ValueError):
                self.send_json(422, {"error": "Hay una cantidad inválida en el pedido."})
                return
            if pid <= 0 or not (1 <= qty <= 99):
                self.send_json(422, {"error": "Hay una cantidad inválida en el pedido."})
                return
            quantities[pid] = quantities.get(pid, 0) + qty
            if quantities[pid] > 99:
                self.send_json(422, {"error": "La cantidad solicitada es demasiado grande."})
                return

        conn = init_db()
        try:
            conn.isolation_level = None
            conn.execute("BEGIN IMMEDIATE")
            selected = []
            total = 0.0
            for pid, qty in quantities.items():
                product = conn.execute(
                    "SELECT id, nombre, stock, precio_venta FROM productos WHERE id = ?",
                    (pid,),
                ).fetchone()
                if not product or int(product["stock"]) < qty or float(product["precio_venta"]) <= 0:
                    conn.execute("ROLLBACK")
                    self.send_json(
                        409,
                        {"error": "Cambió la disponibilidad de un producto. Actualizá el catálogo e intentá de nuevo."},
                    )
                    return
                selected.append((dict(product), qty))
                total += float(product["precio_venta"]) * qty

            cur = conn.execute(
                "INSERT INTO pedidos_web(cliente, telefono, entrega, comentario, total) VALUES (?, ?, ?, ?, ?)",
                (name, phone, delivery, comment, total),
            )
            order_id = cur.lastrowid

            for product, qty in selected:
                upd = conn.execute(
                    "UPDATE productos SET stock = stock - ? WHERE id = ? AND stock >= ?",
                    (qty, product["id"], qty),
                )
                if upd.rowcount != 1:
                    conn.execute("ROLLBACK")
                    self.send_json(409, {"error": "No hay stock suficiente para completar el pedido."})
                    return
                conn.execute(
                    "INSERT INTO pedido_web_items(pedido_id, producto_id, nombre_producto, cantidad, precio_unitario) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (order_id, product["id"], product["nombre"], qty, product["precio_venta"]),
                )
                conn.execute(
                    "INSERT INTO movimientos_stock(producto_id, tipo, cantidad, stock_resultante, detalle) "
                    "VALUES (?, 'Reserva web', ?, ?, ?)",
                    (product["id"], -qty, int(product["stock"]) - qty, f"Pedido #{order_id}"),
                )

            conn.execute("COMMIT")
            confirmed = [
                {
                    "nombre": product["nombre"],
                    "cantidad": qty,
                    "precio_unitario": float(product["precio_venta"]),
                }
                for product, qty in selected
            ]
            self.send_json(
                201,
                {
                    "order_id": order_id,
                    "total": total,
                    "status": "Pendiente de coordinación",
                    "items": confirmed,
                },
            )
        except Exception as exc:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            self.send_json(500, {"error": f"No se pudo completar la solicitud: {exc}"})
        finally:
            conn.close()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path == "/bazar-milonga":
            self.send_response(HTTPStatus.MOVED_PERMANENTLY)
            self.send_header("Location", "/bazar-milonga/")
            self.end_headers()
            return

        if path == "/bazar-milonga/api.php":
            self.handle_bazar_api_get(query)
            return

        if path.startswith("/bazar-milonga/"):
            subpath = path[len("/bazar-milonga/"):]
            if subpath == "index.php":
                subpath = "index.html"
            self.serve_file(BAZAR_WEB_DIR, subpath)
            return

        if path.startswith("/bazar-milonga-docs/"):
            subpath = path[len("/bazar-milonga-docs/"):]
            self.serve_file(BAZAR_DOCS_DIR, subpath)
            return

        self.serve_file(PORTFOLIO_DIR, path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/bazar-milonga/api.php":
            self.handle_bazar_api_post(parse_qs(parsed.query))
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Ruta no encontrada")


def main() -> None:
    port = int(os.environ.get("PORT", "8080"))
    host = os.environ.get("HOST", "0.0.0.0")
    init_db().close()
    server = ThreadingHTTPServer((host, port), PortfolioHandler)
    print(f"Servidor activo en http://{host}:{port}/")
    print(f"  - Portfolio:     http://127.0.0.1:{port}/")
    print(f"  - Bazar Milonga: http://127.0.0.1:{port}/bazar-milonga/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor detenido.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
