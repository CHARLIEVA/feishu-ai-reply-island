"""Tri-source knowledge retrievers: Feishu IM messages, Feishu Docs/Wiki, and Local Workspace."""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from config import lark_cli_path, load_config

STOP_PHRASES = (
    "请问一下", "请问", "麻烦看下", "麻烦问下", "麻烦", "帮我看下", "帮我查下", "帮我",
    "目前", "现在", "这边", "那边", "一下", "一下子", "有没有", "能不能", "可以吗",
    "是在", "是记在", "记在", "放在", "写在", "存在", "记录在", "统计在",
    "哪个", "哪些", "有哪些", "哪里", "在哪", "怎么", "什么", "多少", "为什么", "为啥", "如何",
    "里的呀", "里的啊", "里的呢", "里的吗", "里的", "的呀", "的啊", "的呢", "的吗",
    "吗", "呀", "呢", "啊", "吧", "哈", "哦", "嘛", "咧",
)

SYNONYM_MAP: dict[str, list[str]] = {
    "订单": ["order", "支付"],
    "表": ["数据库", "数据表", "table"],
    "库": ["数据库", "数据表"],
    "会员": ["VIP", "vip"],
    "营收": ["收入", "GMV", "流水"],
    "留存": ["复购", "转化"],
    "协议": ["条款", "规则"],
    "关闭": ["取消", "退订", "解约"],
    "取消": ["关闭", "退订", "解约"],
    "退订": ["取消", "关闭"],
    "自动续费": ["连续包月", "连续订阅", "续费"],
    "续费": ["自动续费", "连续订阅"],
    "退款": ["退费", "售后"],
    "报销": ["费用", "发票"],
    "请假": ["休假", "年假", "考勤"],
}


def _effective_synonyms() -> dict[str, list[str]]:
    merged = {k: list(v) for k, v in SYNONYM_MAP.items()}
    custom = (load_config().get("custom_synonyms") or {})
    if isinstance(custom, dict):
        for k, vals in custom.items():
            if isinstance(k, str) and isinstance(vals, list):
                merged[k.strip()] = [str(x).strip() for x in vals if str(x).strip()]
    return merged

COMPOUND_VERBS = (
    "如何关闭", "怎么关闭", "关闭", "取消", "退订", "解约", "开通", "开启",
    "修改", "查看", "查询", "导出", "同步", "配置", "设置", "申请", "处理", "计算",
)

SKIP_DIRS = {
    ".git",
    ".auth",
    ".chat_extract",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".ruff_cache",
    ".impeccable",
    "feishu-knowledge-assistant",
    "logs",
    "tmp",
    "outputs",
    "output",
}

ALLOWED_EXTS = {
    ".md",
    ".sql",
    ".py",
    ".txt",
    ".yaml",
    ".yml",
    ".toml",
    ".sh",
    ".js",
    ".ts",
    ".json",
    ".html",
}

SECRET_NAME_PATTERNS = re.compile(
    r"(^\.env($|\.)|secret|credential|token|password|private|id_rsa|\.pem$|\.key$|\.p12$)",
    re.IGNORECASE,
)


def _run_lark_json(args: list[str], timeout: int = 20) -> dict[str, Any] | None:
    binary = lark_cli_path()
    if not binary:
        return None
    env = os.environ.copy()
    local_bin = os.path.expanduser("~/.local/bin")
    env["PATH"] = f"{local_bin}:/opt/homebrew/bin:/usr/local/bin:{env.get('PATH', '')}"
    env["LARK_CLI_NO_PROXY_WARN"] = "1"
    try:
        proc = subprocess.run(
            [binary, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    try:
        data = json.loads(proc.stdout)
        return data if isinstance(data, dict) else None
    except ValueError:
        return None


def strip_highlight_tags(text: str) -> str:
    if not text:
        return ""
    return re.sub(r"</?h>", "", text).strip()


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip()).lower()


def extract_terms_heuristic(question: str) -> dict[str, list[str]]:
    """Fast deterministic Chinese/English keyword & multi-query generator."""
    q = (question or "").strip()
    cleaned = q
    for phrase in STOP_PHRASES:
        cleaned = cleaned.replace(phrase, " ")
    cleaned = re.sub(r"[？?！!，,。.\s、：:；;（）()【】\[\]\"'“”‘’]+", " ", cleaned).strip()

    raw_tokens: list[str] = []
    verb_objects: list[str] = []
    for part in cleaned.split():
        # Split on isolated '的' / '在' / '是' / '和' / '跟' / '里'
        subparts = re.split(r"[的在是和跟与里中对把被给]", part)
        for sp in subparts:
            sp = sp.strip()
            if not sp:
                continue
            # Split compound verb+object tokens like "关闭自动续费" -> ["自动续费", "关闭"]
            split_done = False
            for verb in COMPOUND_VERBS:
                if sp.startswith(verb) and len(sp) > len(verb) + 1:
                    rest = sp[len(verb):].strip()
                    short_verb = verb[-2:] if len(verb) > 2 else verb
                    verb_objects.append(rest)
                    raw_tokens.append(rest)
                    raw_tokens.append(short_verb)
                    split_done = True
                    break
            if not split_done and (len(sp) >= 2 or re.fullmatch(r"[A-Za-z0-9_]{2,}", sp) or sp in ("表", "库")):
                raw_tokens.append(sp)

    # Extract common compound terms explicitly if present in original question
    syn_map = _effective_synonyms()
    domain_patterns = [
        r"自动续费", r"连续包月", r"连续包年", r"连续订阅", r"取消续费", r"支付协议",
        r"会员", r"订单", r"支付", r"退款", r"渠道", r"留存", r"复购", r"转化",
        r"报销", r"发票", r"请假", r"审批", r"权限", r"看板", r"埋点", r"表",
        r"[A-Za-z][A-Za-z0-9_.-]{2,}",
    ]
    for pat in domain_patterns:
        for m in re.finditer(pat, q, re.IGNORECASE):
            val = re.sub(r"\s+", "", m.group(0))
            if val not in raw_tokens:
                raw_tokens.append(val)

    # Deduplicate preserving order, preferring more specific terms (drop redundant substring like '会员' if 'AI会员' present)
    terms: list[str] = []
    seen_lower: set[str] = set()
    for tok in raw_tokens:
        low = tok.lower()
        if low in seen_lower or len(tok) == 0:
            continue
        seen_lower.add(low)
        terms.append(tok)

    # Expand synonyms for local search & secondary queries
    expanded_terms = list(terms)
    for tok in terms:
        for syn in syn_map.get(tok.lower(), syn_map.get(tok, [])):
            if syn.lower() not in {t.lower() for t in expanded_terms}:
                expanded_terms.append(syn)

    # Build crisp non-redundant content terms for search queries
    content_terms: list[str] = []
    for t in terms:
        if len(t) < 2:
            continue
        if any(t.lower() != existing.lower() and t.lower() in existing.lower() for existing in content_terms):
            continue
        content_terms.append(t)

    feishu_queries: list[str] = []
    # Prioritize topic+action queries (e.g. "自动续费 关闭", "自动续费 取消") before overly long multi-term AND queries
    verbs_in_q = [t for t in content_terms if t in ("关闭", "取消", "退订", "解约", "开通", "退款", "修改", "申请")]
    nouns_in_q = [t for t in content_terms if t not in verbs_in_q]

    if nouns_in_q and verbs_in_q:
        # Prefer the direct object of the verb (e.g. "关闭自动续费" -> "自动续费"), else longest/last noun
        main_noun = verb_objects[0] if verb_objects else max(reversed(nouns_in_q), key=len)
        main_verb = verbs_in_q[0]
        alt_verbs = syn_map.get(main_verb, [])
        if alt_verbs:
            feishu_queries.append(f"{main_noun} {alt_verbs[0]}")
        feishu_queries.append(f"{main_noun} {main_verb}")
        other_nouns = [n for n in nouns_in_q if n != main_noun]
        if other_nouns:
            feishu_queries.append(f"{other_nouns[0]} {main_noun}")
        else:
            feishu_queries.append(main_noun)
    else:
        if content_terms:
            feishu_queries.append(" ".join(content_terms[:3]))
        # Synonym variant query
        alt_query_terms: list[str] = []
        changed = False
        for t in content_terms[:3]:
            syns = syn_map.get(t.lower(), syn_map.get(t, []))
            if syns and not changed:
                alt_query_terms.append(syns[0])
                changed = True
            else:
                alt_query_terms.append(t)
        if changed and alt_query_terms:
            feishu_queries.append(" ".join(alt_query_terms))
        if len(content_terms) >= 3:
            feishu_queries.append(" ".join([content_terms[0], content_terms[-1]]))

    # If asking about database tables / orders, add a targeted query
    if any(k in q.lower() for k in ("表", "库", "sql", "字段", "数据")):
        anchor = [t for t in content_terms if t not in ("表", "库", "数据")][:2]
        if anchor:
            feishu_queries.append(" ".join(anchor + ["表"]))

    # Dedup queries
    dedup_queries: list[str] = []
    seen_q: set[str] = set()
    for fq in feishu_queries:
        k = fq.strip().lower()
        if k and k not in seen_q:
            seen_q.add(k)
            dedup_queries.append(fq.strip())
    if not dedup_queries and q:
        dedup_queries = [q[:40]]

    # Prioritize action verbs + verb object for doc snippet fetching so we jump straight to the exact rule/how-to section
    doc_focus_terms: list[str] = []
    for t in [*verbs_in_q, *verb_objects]:
        if t not in doc_focus_terms:
            doc_focus_terms.append(t)
        for syn in syn_map.get(t, []):
            if syn not in doc_focus_terms:
                doc_focus_terms.append(syn)
    for t in expanded_terms:
        if t not in doc_focus_terms and t not in ("会员", "VIP"):
            doc_focus_terms.append(t)

    return {
        "feishu_msg_queries": dedup_queries[:3],
        "feishu_doc_queries": dedup_queries[:3],
        "local_terms": expanded_terms[:12],
        "doc_keywords": (doc_focus_terms or expanded_terms)[:6],
    }


def _parse_feishu_time(timestr: str) -> datetime | None:
    if not timestr:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return datetime.strptime(timestr, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(timestr)
    except ValueError:
        return None


def _format_local_iso(dt: datetime) -> str:
    if dt.tzinfo is not None:
        return dt.isoformat()
    return dt.strftime("%Y-%m-%dT%H:%M:%S+08:00")


def _extract_message_text(msg: dict[str, Any]) -> str:
    raw = msg.get("content")
    if isinstance(raw, str):
        text = raw.strip()
        if text.startswith("{"):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    if isinstance(parsed.get("text"), str):
                        return parsed["text"].strip()
                    if isinstance(parsed.get("title"), str):
                        return parsed["title"].strip()
            except ValueError:
                pass
        return text
    return ""


def _fetch_chat_context(chat_id: str, hit_time: str, center_msg_id: str) -> list[dict[str, Any]]:
    dt = _parse_feishu_time(hit_time)
    args = [
        "im",
        "+chat-messages-list",
        "--as",
        "user",
        "--chat-id",
        chat_id,
        "--page-size",
        "8",
        "--order",
        "asc",
        "--no-reactions",
        "--format",
        "json",
    ]
    if dt is not None:
        start_dt = dt - timedelta(minutes=15)
        end_dt = dt + timedelta(minutes=60)
        args.extend(["--start", _format_local_iso(start_dt), "--end", _format_local_iso(end_dt)])
    res = _run_lark_json(args, timeout=8)
    if not res:
        return []
    msgs = (res.get("data") or {}).get("messages") or []
    return [m for m in msgs if isinstance(m, dict) and _extract_message_text(m)]


def search_feishu_messages(
    queries: list[str],
    exclude_message_id: str = "",
    question_text: str = "",
    max_results: int = 10,
) -> list[dict[str, Any]]:
    """Search Feishu IM messages in parallel and enrich top hits with nearby conversation replies."""
    norm_q = normalize_text(question_text)
    raw_hits: dict[str, dict[str, Any]] = {}

    def _run_one(query: str) -> list[dict[str, Any]]:
        res = _run_lark_json(
            [
                "im",
                "+messages-search",
                "--as",
                "user",
                "--query",
                query,
                "--page-size",
                "10",
                "--no-reactions",
                "--format",
                "json",
            ],
            timeout=18,
        )
        if not res:
            return []
        return (res.get("data") or {}).get("messages") or []

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(_run_one, q): idx for idx, q in enumerate(queries)}
        for fut in concurrent.futures.as_completed(futures):
            q_rank = futures[fut]
            try:
                msgs = fut.result()
            except Exception:
                continue
            for pos, m in enumerate(msgs):
                if not isinstance(m, dict):
                    continue
                mid = str(m.get("message_id") or "")
                if not mid or mid == exclude_message_id:
                    continue
                text = _extract_message_text(m)
                if not text or normalize_text(text) == norm_q:
                    continue
                score = (10 - q_rank * 2) + max(0, 10 - pos)
                if mid not in raw_hits:
                    m["_score"] = score
                    raw_hits[mid] = m
                else:
                    raw_hits[mid]["_score"] += score

    ranked = sorted(
        raw_hits.values(),
        key=lambda x: (x.get("_score", 0), str(x.get("create_time") or "")),
        reverse=True,
    )[:max_results]

    # Enrich top 3 distinct chats with surrounding context so replies right after a question are captured
    context_targets: list[tuple[str, str, str]] = []
    seen_chats: set[str] = set()
    for m in ranked:
        cid = str(m.get("chat_id") or "")
        if cid and cid not in seen_chats:
            seen_chats.add(cid)
            context_targets.append((cid, str(m.get("create_time") or ""), str(m.get("message_id") or "")))
        if len(context_targets) >= 2:
            break

    chat_contexts: dict[str, list[dict[str, Any]]] = {}
    if context_targets:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futs = {
                pool.submit(_fetch_chat_context, cid, ts, mid): cid
                for cid, ts, mid in context_targets
            }
            for fut, cid in futs.items():
                try:
                    chat_contexts[cid] = fut.result()
                except Exception:
                    chat_contexts[cid] = []

    items: list[dict[str, Any]] = []
    for idx, m in enumerate(ranked, start=1):
        sender_obj = m.get("sender") if isinstance(m.get("sender"), dict) else {}
        sender_name = str(sender_obj.get("name") or sender_obj.get("id") or "同事")
        chat_type = str(m.get("chat_type") or "")
        chat_name = str(m.get("chat_name") or "")
        if not chat_name:
            if chat_type == "p2p":
                partner_name = sender_name
                partner_id = str((m.get("chat_partner") or {}).get("open_id") or "")
                for cm in chat_contexts.get(cid, []):
                    cm_sender = cm.get("sender") if isinstance(cm.get("sender"), dict) else {}
                    if partner_id and str(cm_sender.get("id") or "") == partner_id and cm_sender.get("name"):
                        partner_name = str(cm_sender["name"])
                        break
                chat_name = f"私聊 · {partner_name}"
            else:
                chat_name = "群聊"
        cid = str(m.get("chat_id") or "")
        text = _extract_message_text(m)

        # Attach surrounding messages if available
        ctx_lines: list[str] = []
        for cm in chat_contexts.get(cid, []):
            cm_id = str(cm.get("message_id") or "")
            if cm_id == exclude_message_id:
                continue
            cm_sender = (cm.get("sender") or {}).get("name") or "同事"
            cm_time = str(cm.get("create_time") or "")
            cm_text = _extract_message_text(cm)
            if cm_text and normalize_text(cm_text) != norm_q:
                ctx_lines.append(f"[{cm_time}] {cm_sender}: {cm_text[:300]}")
        snippet = "\n".join(ctx_lines[:7]) if len(ctx_lines) >= 2 else text[:600]

        items.append(
            {
                "source_id": f"M{idx}",
                "source_type": "feishu_message",
                "title": chat_name,
                "sender": sender_name,
                "time": str(m.get("create_time") or ""),
                "snippet": snippet,
                "url": str(m.get("message_app_link") or ""),
                "chat_id": cid,
                "message_id": str(m.get("message_id") or ""),
            }
        )
    return items


def _clean_doc_fragment(raw: str) -> str:
    text = re.sub(r"</?(?:fragment|title|block|callout|grid|column)[^>]*>", "", raw or "")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _select_best_sections(text: str, keywords: list[str], max_chars: int = 1600) -> str:
    """Rank markdown heading sections by keyword match (heading hits weighted heavily) instead of blindly truncating from char 0."""
    cleaned = _clean_doc_fragment(text)
    if len(cleaned) <= max_chars:
        return cleaned

    kws = [k.lower() for k in keywords if len(k) >= 2]
    # Split on markdown headings (##, ###, etc.) while keeping the heading attached to its section
    parts = re.split(r"(?m)(?=^#{1,4}\s+)", cleaned)
    sections = [p.strip() for p in parts if p.strip()]
    if len(sections) <= 1:
        # Fallback: split by double newlines
        sections = [p.strip() for p in cleaned.split("\n\n") if p.strip()]

    scored: list[tuple[float, int, str]] = []
    for idx, sec in enumerate(sections):
        lines = sec.splitlines()
        head = (lines[0] if lines else "").lower()
        body = sec.lower()
        head_hits = sum(1 for k in kws if k in head)
        body_hits = sum(1 for k in kws if k in body)
        step_bonus = 2.0 if any(m in sec for m in ("—", "->", "→", "1.", "入口", "路径", "步骤", "依次进入", "说明")) else 0.0
        score = head_hits * 7.0 + body_hits * 2.0 + step_bonus
        scored.append((score, idx, sec))

    scored.sort(key=lambda x: (x[0], -x[1]), reverse=True)
    chosen: list[tuple[int, str]] = []
    used = 0
    for score, idx, sec in scored:
        if used >= max_chars:
            break
        remaining = max_chars - used
        if len(sec) <= remaining:
            chosen.append((idx, sec))
            used += len(sec) + 2
        elif not chosen or remaining >= 280:
            chosen.append((idx, sec[:remaining]))
            used = max_chars
    # Keep highest-scoring sections FIRST so downstream truncation never chops off the exact answer section
    return "\n\n".join(sec for _, sec in chosen)[:max_chars]


def _fetch_doc_keyword_excerpt(url_or_token: str, keywords: list[str]) -> str:
    filtered_kw = [k for k in keywords if len(k) >= 2]
    kw_expr = "|".join(re.escape(k) for k in filtered_kw[:6])
    if not kw_expr:
        return ""
    res = _run_lark_json(
        [
            "docs",
            "+fetch",
            "--as",
            "user",
            "--doc",
            url_or_token,
            "--scope",
            "keyword",
            "--keyword",
            kw_expr,
            "--context-before",
            "1",
            "--context-after",
            "4",
            "--doc-format",
            "markdown",
            "--format",
            "json",
        ],
        timeout=10,
    )
    if not res:
        return ""
    data = res.get("data") or {}
    # lark-cli docs +fetch returns content inside data.document.content
    doc_obj = data.get("document") if isinstance(data.get("document"), dict) else {}
    for container in (doc_obj, data):
        for key in ("content", "markdown", "text"):
            val = container.get(key)
            if isinstance(val, str) and val.strip():
                return _select_best_sections(val, filtered_kw, max_chars=1600)
    blocks = data.get("blocks") or data.get("matches")
    if isinstance(blocks, list) and blocks:
        joined = "\n".join(str(b) for b in blocks[:6])
        return _select_best_sections(joined, filtered_kw, max_chars=1600)
    return ""


def search_feishu_docs(
    queries: list[str],
    keyword_terms: list[str],
    max_results: int = 8,
) -> list[dict[str, Any]]:
    """Search Feishu Docs/Wiki/Sheets/Minutes and fetch relevant excerpts for top docs."""
    by_token: dict[str, dict[str, Any]] = {}

    def _run_one(query: str) -> list[dict[str, Any]]:
        res = _run_lark_json(
            [
                "docs",
                "+search",
                "--as",
                "user",
                "--query",
                query,
                "--page-size",
                "8",
                "--format",
                "json",
            ],
            timeout=18,
        )
        if not res:
            return []
        return (res.get("data") or {}).get("results") or []

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(_run_one, q): idx for idx, q in enumerate(queries)}
        for fut in concurrent.futures.as_completed(futures):
            q_rank = futures[fut]
            try:
                results = fut.result()
            except Exception:
                continue
            for pos, item in enumerate(results):
                if not isinstance(item, dict):
                    continue
                meta = item.get("result_meta") if isinstance(item.get("result_meta"), dict) else {}
                token = str(meta.get("token") or meta.get("url") or "")
                if not token:
                    continue
                score = (10 - q_rank * 2) + max(0, 8 - pos)
                if token not in by_token:
                    item["_score"] = score
                    by_token[token] = item
                else:
                    by_token[token]["_score"] += score

    ranked = sorted(
        by_token.values(),
        key=lambda x: (
            x.get("_score", 0),
            str((x.get("result_meta") or {}).get("update_time_iso") or ""),
        ),
        reverse=True,
    )[:max_results]

    # Fetch rich keyword excerpts for top 4 DOCX/DOC/WIKI hits in parallel
    fetch_targets: list[tuple[int, str]] = []
    for idx, item in enumerate(ranked):
        meta = item.get("result_meta") or {}
        doc_type = str(meta.get("doc_types") or item.get("entity_type") or "").upper()
        url_or_token = str(meta.get("url") or meta.get("token") or "")
        if url_or_token and doc_type in ("DOC", "DOCX", "WIKI"):
            fetch_targets.append((idx, url_or_token))
        if len(fetch_targets) >= 4:
            break

    excerpts: dict[int, str] = {}
    if fetch_targets:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futs = {
                pool.submit(_fetch_doc_keyword_excerpt, target, keyword_terms): idx
                for idx, target in fetch_targets
            }
            for fut, idx in futs.items():
                try:
                    excerpts[idx] = fut.result()
                except Exception:
                    excerpts[idx] = ""

    items: list[dict[str, Any]] = []
    for idx, item in enumerate(ranked):
        meta = item.get("result_meta") or {}
        title = strip_highlight_tags(str(item.get("title_highlighted") or "未命名文档"))
        summary = strip_highlight_tags(str(item.get("summary_highlighted") or ""))
        rich = excerpts.get(idx, "")
        snippet = rich if rich else summary
        doc_type = str(meta.get("doc_types") or item.get("entity_type") or "DOC")
        update_iso = str(meta.get("update_time_iso") or "")[:16].replace("T", " ")
        owner = str(meta.get("edit_user_name") or meta.get("owner_name") or "")
        items.append(
            {
                "source_id": f"D{idx + 1}",
                "source_type": "feishu_doc",
                "doc_type": doc_type,
                "title": title,
                "sender": owner,
                "time": update_iso,
                "snippet": snippet[:1400],
                "url": str(meta.get("url") or ""),
            }
        )
    return items


def search_local_workspace(
    roots: list[str],
    terms: list[str],
    max_results: int = 6,
) -> list[dict[str, Any]]:
    """Fast pure-Python local workspace search over docs, SQL, and code (excluding secrets)."""
    clean_terms = [t.lower() for t in terms if len(t) >= 2 or t in ("表", "库")]
    if not clean_terms or not roots:
        return []

    scored_hits: list[tuple[float, dict[str, Any]]] = []
    for root_str in roots:
        root = Path(root_str).expanduser()
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [
                d
                for d in dirnames
                if d not in SKIP_DIRS and not d.startswith(".")
            ]
            for fname in filenames:
                if SECRET_NAME_PATTERNS.search(fname):
                    continue
                fpath = Path(dirpath) / fname
                if fpath.suffix.lower() not in ALLOWED_EXTS:
                    continue
                try:
                    stat = fpath.stat()
                    if stat.st_size == 0 or stat.st_size > 800_000:
                        continue
                    text = fpath.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue

                lower_text = text.lower()
                matched_terms = [t for t in clean_terms if t in lower_text]
                if not matched_terms:
                    continue

                lines = text.splitlines()
                best_line_idx = 0
                best_window_score = 0.0
                filename_bonus = sum(
                    2.5 for t in matched_terms if t in fname.lower()
                )
                ext_bonus = 2.0 if fpath.suffix.lower() in (".md", ".sql") else (1.0 if fpath.suffix.lower() == ".py" else 0.0)

                # Find highest-scoring line
                hit_lines: list[tuple[int, float]] = []
                for li, line in enumerate(lines):
                    ll = line.lower()
                    line_score = sum(
                        (2.0 if len(t) >= 3 else 1.0)
                        for t in matched_terms
                        if t in ll
                    )
                    if line_score > 0:
                        hit_lines.append((li, line_score))

                if not hit_lines:
                    continue

                # Score sliding window ±8 lines around each hit line
                for li, _ in hit_lines[:60]:
                    w_start = max(0, li - 8)
                    w_end = min(len(lines), li + 9)
                    window_str = "\n".join(lines[w_start:w_end]).lower()
                    distinct_in_window = sum(
                        (3.0 if len(t) >= 3 else 1.5)
                        for t in matched_terms
                        if t in window_str
                    )
                    if distinct_in_window > best_window_score:
                        best_window_score = distinct_in_window
                        best_line_idx = li

                total_score = best_window_score + len(matched_terms) * 1.5 + filename_bonus + ext_bonus
                start_line = max(0, best_line_idx - 8)
                end_line = min(len(lines), best_line_idx + 12)
                snippet = "\n".join(
                    f"第{idx + 1}行: {lines[idx]}" for idx in range(start_line, end_line)
                )[:1200]
                rel_path = str(fpath.relative_to(root)) if fpath.is_relative_to(root) else str(fpath)

                scored_hits.append(
                    (
                        total_score,
                        {
                            "source_type": "local_file",
                            "title": f"{rel_path} (L{start_line + 1}-L{end_line})",
                            "sender": "本地工作区",
                            "time": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
                            "snippet": snippet,
                            "url": f"file://{fpath}",
                            "file_path": str(fpath),
                            "line_start": start_line + 1,
                        },
                    )
                )

    scored_hits.sort(key=lambda x: x[0], reverse=True)
    results: list[dict[str, Any]] = []
    for idx, (_, item) in enumerate(scored_hits[:max_results], start=1):
        item["source_id"] = f"L{idx}"
        results.append(item)
    return results
