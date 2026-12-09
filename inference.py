"""Worker process: each request has a private Owlready2 World and a bounded Java heap."""

from io import BytesIO
import json
import os
import subprocess
import sys
from pathlib import Path

from rdflib import Graph, URIRef, RDF
from settings import CONFIG, ROOT, asset


def infer(graph, req, ontology=None):
    payload = json.dumps(
        {"turtle": graph.serialize(format="turtle"), "iri": str(req), "ontology": ontology},
        ensure_ascii=False,
    )
    try:
        done = subprocess.run(
            [sys.executable, "-X", "utf8", str(Path(__file__).resolve()), "--worker"],
            input=payload,
            capture_output=True,
            encoding="utf8",
            timeout=CONFIG["reasoner"]["timeout_seconds"] + 12,
            cwd=ROOT,
        )
        if done.returncode:
            raise RuntimeError(done.stderr[-600:] or "推理进程异常退出")
        return json.loads(done.stdout)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        return {
            "status": "error",
            "message": "HermiT 未完成推理，请检查 Java 环境或超时设置。",
            "detail": str(exc)[:300],
        }


def worker():
    import owlready2 as ow
    from owlready2 import reasoning

    data = json.load(sys.stdin)
    ow.JAVA_EXE = CONFIG["reasoner"]["java"]
    reasoning.JAVA_MEMORY = CONFIG["reasoner"]["heap_mb"]
    world = ow.World()
    try:
        with (BytesIO(data["ontology"].encode("utf8")) if data.get("ontology") else asset("ontology").open("rb")) as stream:
            ontology = world.get_ontology(asset("ontology").as_uri()).load(
                fileobj=stream
            )
        raw = Graph().parse(data=data["turtle"], format="turtle")
        db = world.as_rdflib_graph()
        with ontology:
            for triple in raw:
                db.add(triple)
        # Owlready2 invokes its bundled HermiT. Bound the Java child as well as the wrapper.
        original = subprocess.check_output

        def bounded(*args, **kwargs):
            kwargs.setdefault("timeout", CONFIG["reasoner"]["timeout_seconds"])
            return original(*args, **kwargs)

        reasoning.subprocess.check_output = bounded
        try:
            ow.sync_reasoner(world, debug=0)
        finally:
            reasoning.subprocess.check_output = original
        entity = world[data["iri"]]
        types = sorted(
            {
                c.iri.split("#")[-1]
                for c in entity.INDIRECT_is_a
                if getattr(c, "iri", None)
                and (URIRef(data["iri"]), RDF.type, URIRef(c.iri)) not in raw
                and "#" in c.iri
            }
        )
        return {
            "status": "consistent",
            "classes": types,
            "classIris": sorted(str(c.iri) for c in entity.INDIRECT_is_a
                                if getattr(c, "iri", None) and c.iri.split("#")[-1] in types),
            "engine": "Owlready2 / HermiT",
        }
    except ow.OwlReadyInconsistentOntologyError:
        return {
            "status": "inconsistent",
            "message": "HermiT 判定本句实例与 OWL 公理不一致。",
        }
    finally:
        world.close()


if __name__ == "__main__":
    print(json.dumps(worker(), ensure_ascii=False))
