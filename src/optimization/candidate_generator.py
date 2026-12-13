"""Generate and precheck a complete model-written RTL candidate."""

import hashlib
import json
import re
import time
import uuid
from pathlib import Path

from .analyzer import analyze, strip_comments
from .llm_client import LLMError, generate

EXTERNAL_RTL = re.compile(
    r"\x60include\b|\$(?:system|fopen|readmem[hb]|finish|stop|display)\b|\b(?:blackbox|whitebox)\b",
    re.I,
)


def digest(source):
    normalized = re.sub(r"\s+", "", strip_comments(source))
    return hashlib.sha256(normalized.encode()).hexdigest()


def result(status, **fields):
    return dict(status=status, candidate_path=None, strategy=None,
                error_type=None, error_log=None) | fields


class CandidateGenerator:
    def __init__(self, outdir="runs/d_candidates", yosys="yosys", client=generate, enable_llm=True):
        self.outdir = Path(outdir).resolve()
        self.yosys = yosys
        self.client = client
        self.enable_llm = enable_llm
        self.seen = set()
        self.attempts = {}
        self.analysis_cache = {}

    def profile(self, path, top):
        key = (str(Path(path).resolve()), hashlib.sha256(Path(path).read_bytes()).hexdigest(), top)
        if key not in self.analysis_cache:
            self.analysis_cache[key] = analyze(path, top, self.yosys, self.enrich)
        return self.analysis_cache[key]

    def optimize(self, current_rtl, feedback=None):
        feedback = feedback or {}
        start = time.monotonic()
        usage = {}
        strategy_id = None

        try:
            path = Path(current_rtl).resolve()
            source = path.read_text(encoding="utf-8")
            profile = self.profile(path, feedback.get("top"))
            if profile["netlist_status"] == "error":
                return result("error", error_type="parent_analysis_error", error_log=profile.get("error"))

            scope = str(feedback.get("run_id") or feedback.get("golden_rtl") or path)
            parent_hash = digest(source)
            self.seen.add((scope, parent_hash))
            if not self.enable_llm:
                return result("failed", error_type="no_rule_candidate",
                              error_log="V5.4.1 requires model generation.")

            strategy_id, hint, prompt = self.plan(source, profile, feedback)
            response, usage = self.client(
                prompt,
                max_tokens=int(feedback.get("max_output_tokens", 4096)),
                temperature=float(feedback.get("temperature", 0.5)),
            )
            candidate = response["rtl"].strip()
            candidate_hash = digest(candidate)
            meta = dict(
                strategy=str(response.get("strategy") or hint)[:300],
                strategy_id=strategy_id,
                source="llm",
                parent_hash=parent_hash,
                candidate_hash=candidate_hash,
                usage=usage,
                generation_time=round(time.monotonic() - start, 3),
                verification_status="not_run",
            )
            if response.get("provider_model"):
                meta["provider_model"] = response["provider_model"]

            if (scope, candidate_hash) in self.seen:
                return result("failed", error_type="duplicate", error_log="Repeated RTL", **meta)
            self.seen.add((scope, candidate_hash))
            if not re.search(r"\bmodule\b", candidate) or EXTERNAL_RTL.search(strip_comments(candidate)):
                return result("failed", error_type="unsafe_or_incomplete_rtl", **meta)

            folder = self.outdir / uuid.uuid4().hex
            folder.mkdir(parents=True)
            target = folder / "candidate.v"
            target.write_text(candidate + "\n", encoding="utf-8")
            candidate_profile = self.profile(target, profile["top"])
            if candidate_profile["netlist_status"] == "error":
                return result("failed", error_type="syntax_or_elaboration",
                              error_log=candidate_profile.get("error"), **meta)
            if profile["ports"] is not None and any(
                profile.get(key) != candidate_profile.get(key)
                for key in ("ports", "port_order", "parameters")
            ):
                return result("failed", error_type="interface_mismatch", **meta)

            output = result("success", candidate_path=str(target), candidate_id=folder.name,
                            precheck=candidate_profile["netlist_status"], **meta)
            (folder / "generation.json").write_text(
                json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            return output
        except LLMError as error:
            return result("timeout" if error.kind == "api_timeout" else "error",
                          strategy_id=strategy_id, error_type=error.kind, error_log=str(error),
                          usage=getattr(error, "usage", usage),
                          generation_time=round(time.monotonic() - start, 3))
        except (OSError, ValueError, KeyError, TypeError) as error:
            return result("error", error_type="generation_error", error_log=str(error),
                          usage=usage, strategy_id=strategy_id)

    def optimize_batch(self, current_rtl, feedback=None, max_candidates=3):
        return [self.optimize(current_rtl, feedback) for _ in range(max_candidates)]
