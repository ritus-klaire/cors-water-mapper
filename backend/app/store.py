"""Storage backends. PostGIS for real use; in-memory for tests and no-DB demos (STORE=memory)."""
from __future__ import annotations
import json, os
from datetime import date

COLS = ["asset_id", "asset_type", "survey_method", "accuracy_m", "n_readings", "spread_m",
        "surveyed_at", "surveyed_by", "material", "diameter_mm", "install_year", "condition",
        "notes", "source_note", "quality_flag"]

class MemoryStore:
    def __init__(self):
        self.assets: dict[str, dict] = {}
        self.edges: dict[str, dict] = {}
        self.users: dict[str, dict] = {}
    def count_users(self): return len(self.users)
    def get_user(self, name): return self.users.get(name.lower())
    def list_users(self): return list(self.users.values())
    def create_user(self, name, pw_hash, role): self.users[name.lower()] = {"username": name, "password_hash": pw_hash, "role": role, "active": True}
    def set_user_active(self, name, active): self.users[name.lower()]["active"] = active
    def set_user_password(self, name, pw_hash): self.users[name.lower()]["password_hash"] = pw_hash
    def upsert(self, assets, edges):
        for a in assets: self.assets[a["asset_id"]] = {**a, "quality_flag": "unchecked"}
        for e in edges: self.edges[e["edge_id"]] = {**e, "quality_flag": "unchecked"}
    def all_assets(self): return list(self.assets.values())
    def all_edges(self): return list(self.edges.values())
    def set_flags(self, asset_flags, edge_flags):
        for k, v in asset_flags.items(): self.assets[k]["quality_flag"] = v
        for k, v in edge_flags.items(): self.edges[k]["quality_flag"] = v
    def query(self, asset_type=None, flagged=None, bbox=None, limit=1000, offset=0, survey_method=None, condition=None):
        out = []
        for a in self.assets.values():
            if asset_type and a["asset_type"] != asset_type: continue
            if flagged is not None and (a["quality_flag"] not in ("ok",)) != flagged: continue
            if survey_method and a.get("survey_method") != survey_method: continue
            if condition and a.get("condition") != condition: continue
            if bbox:
                xs = [c[0] for c in _coords(a["geometry"])]; ys = [c[1] for c in _coords(a["geometry"])]
                if max(xs) < bbox[0] or min(xs) > bbox[2] or max(ys) < bbox[1] or min(ys) > bbox[3]: continue
            out.append(a)
        return out[offset:offset + limit]
    def get(self, asset_id): return self.assets.get(asset_id)
    def clear(self): self.assets.clear(); self.edges.clear()

def _coords(g):
    if g["type"] == "Point": return [g["coordinates"]]
    if g["type"] == "Polygon": return [c for ring in g["coordinates"] for c in ring]
    return g["coordinates"]

class PostgisStore:
    def __init__(self, dsn: str):
        import psycopg2, psycopg2.extras
        self.pg, self.extras, self.dsn = psycopg2, psycopg2.extras, dsn
    def _conn(self): return self.pg.connect(self.dsn)
    _USERS_DDL = ("CREATE TABLE IF NOT EXISTS users (username text PRIMARY KEY, password_hash text NOT NULL, "
                  "role text NOT NULL CHECK (role IN ('viewer','collector','admin')), active boolean NOT NULL DEFAULT true, "
                  "created_at timestamptz NOT NULL DEFAULT now())")
    def _ensure_users(self):
        if not getattr(self, "_users_ok", False):
            with self._conn() as c, c.cursor() as cur: cur.execute(self._USERS_DDL)
            self._users_ok = True
    def count_users(self):
        self._ensure_users(); return self._rows("SELECT count(*) AS n FROM users")[0]["n"]
    def get_user(self, name):
        self._ensure_users(); r = self._rows("SELECT username, password_hash, role, active FROM users WHERE lower(username)=lower(%s)", (name,)); return r[0] if r else None
    def list_users(self):
        self._ensure_users(); return self._rows("SELECT username, password_hash, role, active FROM users ORDER BY username")
    def create_user(self, name, pw_hash, role):
        self._ensure_users()
        with self._conn() as c, c.cursor() as cur: cur.execute("INSERT INTO users (username, password_hash, role) VALUES (%s,%s,%s)", (name, pw_hash, role))
    def set_user_password(self, name, pw_hash):
        self._ensure_users()
        with self._conn() as c, c.cursor() as cur: cur.execute("UPDATE users SET password_hash=%s WHERE lower(username)=lower(%s)", (pw_hash, name))
    def set_user_active(self, name, active):
        self._ensure_users()
        with self._conn() as c, c.cursor() as cur: cur.execute("UPDATE users SET active=%s WHERE lower(username)=lower(%s)", (active, name))
    def _rows(self, sql, args=()):
        with self._conn() as c, c.cursor(cursor_factory=self.extras.RealDictCursor) as cur:
            cur.execute(sql, args); return [self._fix(dict(r)) for r in cur.fetchall()]
    @staticmethod
    def _fix(r):
        if "geometry" in r and isinstance(r["geometry"], str): r["geometry"] = json.loads(r["geometry"])
        for k in ("accuracy_m", "length_m", "spread_m"):
            if r.get(k) is not None: r[k] = float(r[k])
        if r.get("n_readings") is not None: r["n_readings"] = int(r["n_readings"])
        return r
    # Columns and the survey-method constraint this version needs. The app adds them itself, like the
    # users table, so a deployment cannot break on a database where db/migrations/005 or 006 was not
    # run yet. Every statement is idempotent; db/migrations/006 does the same work by hand.
    _SCHEMA_DDL = ("ALTER TABLE assets ADD COLUMN IF NOT EXISTS n_readings integer; "
                   "ALTER TABLE assets ADD COLUMN IF NOT EXISTS spread_m numeric; "
                   "ALTER TABLE assets ADD COLUMN IF NOT EXISTS source_note text; "
                   "ALTER TABLE assets DROP CONSTRAINT IF EXISTS assets_survey_method_check; "
                   "ALTER TABLE assets ADD CONSTRAINT assets_survey_method_check CHECK (survey_method IS NULL OR "
                   "survey_method IN ('cors_rtk','dgps','handheld_gps','digitized_from_map','gnss_handheld','gnss_rtk','open_source_dataset'))")
    def _ensure_schema(self):
        if not getattr(self, "_schema_ok", False):
            with self._conn() as c, c.cursor() as cur: cur.execute(self._SCHEMA_DDL)
            self._schema_ok = True
    def upsert(self, assets, edges):
        self._ensure_schema()
        with self._conn() as c, c.cursor() as cur:
            for a in assets:
                cur.execute("""
                  INSERT INTO assets (asset_id, asset_type, geom, survey_method, accuracy_m, n_readings, spread_m,
                                      surveyed_at, surveyed_by, material, diameter_mm, install_year, condition, notes, source_note)
                  VALUES (%(asset_id)s, %(asset_type)s, ST_SetSRID(ST_GeomFromGeoJSON(%(g)s), 4326), %(survey_method)s,
                          %(accuracy_m)s, %(n_readings)s, %(spread_m)s, %(surveyed_at)s, %(surveyed_by)s,
                          %(material)s, %(diameter_mm)s, %(install_year)s, %(condition)s, %(notes)s, %(source_note)s)
                  ON CONFLICT (asset_id) DO UPDATE SET asset_type=EXCLUDED.asset_type, geom=EXCLUDED.geom,
                    survey_method=EXCLUDED.survey_method, accuracy_m=EXCLUDED.accuracy_m,
                    n_readings=EXCLUDED.n_readings, spread_m=EXCLUDED.spread_m, surveyed_at=EXCLUDED.surveyed_at,
                    surveyed_by=EXCLUDED.surveyed_by, material=EXCLUDED.material, diameter_mm=EXCLUDED.diameter_mm,
                    install_year=EXCLUDED.install_year, condition=EXCLUDED.condition, notes=EXCLUDED.notes,
                    source_note=EXCLUDED.source_note, quality_flag='unchecked', updated_at=now()
                """, {**a, "g": json.dumps(a["geometry"])})
            for e in edges:
                cur.execute("""
                  INSERT INTO network_edges (edge_id, from_asset, to_asset, length_m, pipeline_asset)
                  VALUES (%(edge_id)s, %(from_asset)s, %(to_asset)s, %(length_m)s, %(pipeline_asset)s)
                  ON CONFLICT (edge_id) DO UPDATE SET from_asset=EXCLUDED.from_asset, to_asset=EXCLUDED.to_asset,
                    length_m=EXCLUDED.length_m, pipeline_asset=EXCLUDED.pipeline_asset, quality_flag='unchecked'
                """, e)
    _SEL = "SELECT " + ", ".join(COLS) + ", ST_AsGeoJSON(geom) AS geometry FROM assets"
    def all_assets(self):
        self._ensure_schema()
        return self._rows(self._SEL + " ORDER BY asset_id")
    def all_edges(self): return self._rows("SELECT edge_id, from_asset, to_asset, length_m, pipeline_asset, quality_flag FROM network_edges ORDER BY edge_id")
    def set_flags(self, asset_flags, edge_flags):
        with self._conn() as c, c.cursor() as cur:
            cur.executemany("UPDATE assets SET quality_flag=%s WHERE asset_id=%s", [(v, k) for k, v in asset_flags.items()])
            cur.executemany("UPDATE network_edges SET quality_flag=%s WHERE edge_id=%s", [(v, k) for k, v in edge_flags.items()])
    def query(self, asset_type=None, flagged=None, bbox=None, limit=1000, offset=0, survey_method=None, condition=None):
        self._ensure_schema()
        w, args = [], []
        if asset_type: w.append("asset_type = %s"); args.append(asset_type)
        if flagged is True: w.append("quality_flag <> 'ok'")
        if flagged is False: w.append("quality_flag = 'ok'")
        if survey_method: w.append("survey_method = %s"); args.append(survey_method)
        if condition: w.append("condition = %s"); args.append(condition)
        if bbox: w.append("geom && ST_MakeEnvelope(%s,%s,%s,%s,4326)"); args += list(bbox)
        sql = self._SEL + (" WHERE " + " AND ".join(w) if w else "") + " ORDER BY asset_id LIMIT %s OFFSET %s"
        return self._rows(sql, args + [limit, offset])
    def get(self, asset_id):
        self._ensure_schema()
        r = self._rows(self._SEL + " WHERE asset_id = %s", (asset_id,)); return r[0] if r else None
    def clear(self):
        with self._conn() as c, c.cursor() as cur: cur.execute("TRUNCATE assets, network_edges")

def make_store():
    if os.getenv("STORE", "postgis") == "memory": return MemoryStore()
    return PostgisStore(os.getenv("DATABASE_URL", "postgresql://cors:cors@localhost:5432/cors"))
