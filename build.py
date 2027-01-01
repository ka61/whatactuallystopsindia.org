#!/usr/bin/env python3
"""
Static Site Generator for whatactuallystopsindia.com
====================================================
Multi-series hierarchical documentary reference portal:
  - /                       : Compact Series Portal Home
  - /series/index.html      : Series 1: What Actually Stops India (52 episodes, dossiers at /episodes/epXX.html)
  - /population/index.html  : Series 2: India: The 1.5 Billion Story (7 parts, dossiers at /population/episodes/epXX.html)
  - /emigration/index.html  : Series 3: India Beyond Borders (Prologue + 20 parts, dossiers at /emigration/episodes/epXX.html)

Runs automated internal link, image, and optional local hygiene checks on every build.
"""

import argparse
import html
import json
import pathlib
import re
import shutil
from collections import Counter, OrderedDict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set

ROOT = pathlib.Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
ASSETS_DIR = ROOT / "assets"
DIST_DIR = ROOT / "dist"


def _load_local_hygiene_regex() -> Optional[re.Pattern]:
    p = ROOT / ".local_leak_patterns.txt"
    if not p.exists():
        return None
    pats = [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.strip().startswith("#")]
    return re.compile("(?:" + "|".join(pats) + ")", re.I) if pats else None


LOCAL_HYGIENE_RE = _load_local_hygiene_regex()

SERIES1_SEASON_ORDER = [
    "S00", "S01", "S02", "S03", "S04", "S05", "S06",
    "S07", "S08", "S09", "S10", "S11", "S12", "CF",
]
POP_SEASON_ORDER = ["P1", "P2", "P3", "P4", "P5", "P6", "P7"]
EMIG_SEASON_ORDER = ["ERA0", "ERA1", "ERA2", "ERA3", "ERA4"]

SCHOLAR_JS = """<script>
(function () {
  var body = document.body;
  var openBtn = document.querySelector('[data-rail-open]');
  var closeBtn = document.querySelector('[data-rail-close]');
  var backdrop = document.querySelector('[data-rail-backdrop]');
  function setRail(on) { body.classList.toggle('rail-open', !!on); }
  if (openBtn) openBtn.addEventListener('click', function () { setRail(true); });
  if (closeBtn) closeBtn.addEventListener('click', function () { setRail(false); });
  if (backdrop) backdrop.addEventListener('click', function () { setRail(false); });

  var tabBar = document.querySelector('[data-tab-group]');
  function activateTab(targetId, pushHash) {
    if (!tabBar || !targetId) return;
    var btns = tabBar.querySelectorAll('[data-tab-target]');
    var panels = document.querySelectorAll('[data-tab-panel]');
    var matched = false;
    btns.forEach(function (b) {
      var on = b.getAttribute('data-tab-target') === targetId;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
      if (on) matched = true;
    });
    if (!matched) return;
    panels.forEach(function (p) {
      if (targetId === 'tab-all') p.classList.add('is-active');
      else p.classList.toggle('is-active', p.id === targetId);
    });
    if (pushHash && history.replaceState) {
      history.replaceState(null, '', '#' + targetId);
    }
  }
  if (tabBar) {
    tabBar.addEventListener('click', function (e) {
      var btn = e.target.closest('[data-tab-target]');
      if (!btn) return;
      e.preventDefault();
      activateTab(btn.getAttribute('data-tab-target'), true);
      if (window.scrollY > 260) window.scrollTo(0, 0);
    });
    document.addEventListener('click', function (e) {
      var link = e.target.closest('[data-open-tab]');
      if (!link) return;
      var tid = link.getAttribute('data-open-tab');
      if (tid === 'tab-all' || document.getElementById(tid)) {
        e.preventDefault();
        activateTab(tid, true);
        setRail(false);
        var targetEl = document.getElementById(tid);
        if (targetEl && tid !== 'tab-all') targetEl.scrollIntoView({ behavior: 'auto', block: 'start' });
      }
    });
    function syncHash() {
      var h = (window.location.hash || '').replace(/^#/, '');
      if (h === 'tab-all' || (h && document.getElementById(h) && document.getElementById(h).hasAttribute('data-tab-panel'))) {
        activateTab(h, false);
      }
    }
    window.addEventListener('hashchange', syncHash);
    syncHash();
  }

  var entries = Array.prototype.slice.call(document.querySelectorAll('[data-ep-entry]'));
  var searchForm = document.querySelector('[data-gs-search-form]');
  var searchInput = document.querySelector('[data-gs-search]');
  var clearBtn = document.querySelector('[data-gs-clear]');
  var statsEl = document.querySelector('[data-result-stats]');
  var filterBar = document.querySelector('[data-active-filter]');
  var filterText = document.querySelector('[data-active-filter-text]');
  var emptyState = document.querySelector('[data-empty-state]');

  var curSeason = 'ALL';
  var curAgency = 'ALL';
  var curPage = 1;
  var pageSize = 25;
  var showAll = false;
  var pagWrap = document.querySelector('[data-gs-pagination]');
  var pagBtns = document.querySelector('[data-gs-page-btns]');
  var pagInfo = document.querySelector('[data-gs-page-info]');

  function applyScholarFilters(resetPage) {
    if (!entries.length) return;
    if (resetPage) curPage = 1;
    var q = (searchInput ? searchInput.value : '').trim().toLowerCase();
    if (clearBtn) clearBtn.classList.toggle('is-visible', q.length > 0);
    var matched = [];
    entries.forEach(function (el) {
      var sOk = (curSeason === 'ALL') || (el.getAttribute('data-season') === curSeason);
      var aOk = (curAgency === 'ALL') || ((el.getAttribute('data-agencies') || '').toLowerCase().indexOf('|' + curAgency.toLowerCase() + '|') !== -1);
      var qOk = (!q) || ((el.getAttribute('data-haystack') || '').indexOf(q) !== -1);
      if (sOk && aOk && qOk) matched.push(el);
      el.classList.add('is-hidden');
    });

    var totalMatched = matched.length;
    var totalPages = Math.max(1, Math.ceil(totalMatched / pageSize));
    if (curPage > totalPages) curPage = totalPages;
    var startIdx = showAll ? 0 : (curPage - 1) * pageSize;
    var endIdx = showAll ? totalMatched : Math.min(totalMatched, startIdx + pageSize);
    for (var i = startIdx; i < endIdx; i++) {
      matched[i].classList.remove('is-hidden');
    }

    if (statsEl) {
      var rngTxt = totalMatched > 0 ? ('Showing ' + (startIdx + 1) + '–' + endIdx + ' of ' + totalMatched) : 'Showing 0';
      var tail = (totalMatched < entries.length) ? (' matching episodes (' + entries.length + ' total)') : ' episodes';
      statsEl.textContent = rngTxt + tail + ' · Primary public records';
    }
    if (emptyState) emptyState.classList.toggle('is-visible', totalMatched === 0);

    if (pagWrap && pagBtns && pagInfo) {
      pagWrap.classList.toggle('is-hidden', totalMatched <= pageSize);
      if (totalMatched > pageSize) {
        var htmlBtns = [];
        if (!showAll) {
          htmlBtns.push('<button type="button" class="gs-page-btn" data-go-page="' + (curPage - 1) + '"' + (curPage <= 1 ? ' disabled' : '') + '>← Prev</button>');
          for (var p = 1; p <= totalPages; p++) {
            htmlBtns.push('<button type="button" class="gs-page-btn' + (p === curPage ? ' is-active' : '') + '" data-go-page="' + p + '">' + p + '</button>');
          }
          htmlBtns.push('<button type="button" class="gs-page-btn" data-go-page="' + (curPage + 1) + '"' + (curPage >= totalPages ? ' disabled' : '') + '>Next →</button>');
          htmlBtns.push('<button type="button" class="gs-page-btn" data-toggle-all="1">Show all (' + totalMatched + ')</button>');
          pagInfo.textContent = 'Page ' + curPage + ' of ' + totalPages;
        } else {
          htmlBtns.push('<button type="button" class="gs-page-btn is-active" data-toggle-all="0">Back to 25 / page</button>');
          pagInfo.textContent = 'Showing all ' + totalMatched + ' episodes';
        }
        pagBtns.innerHTML = htmlBtns.join('');
      }
    }

    var parts = [];
    if (curSeason !== 'ALL') {
      var activeBtn = document.querySelector('[data-filter-season="' + curSeason + '"]');
      var tLbl = (activeBtn && activeBtn.getAttribute('data-topic-name')) || curSeason;
      parts.push('Section: ' + tLbl);
    }
    if (curAgency !== 'ALL') parts.push('Archive: ' + curAgency);
    if (q) parts.push('Query: "' + q + '"');
    if (filterBar && filterText) {
      filterBar.classList.toggle('is-visible', parts.length > 0);
      filterText.textContent = 'Filtered by ' + parts.join(' · ') + ' (' + totalMatched + ' results)';
    }

    document.querySelectorAll('[data-filter-season]').forEach(function (el) {
      el.classList.toggle('is-active', el.getAttribute('data-filter-season') === curSeason);
    });
    document.querySelectorAll('[data-filter-agency]').forEach(function (el) {
      el.classList.toggle('is-active', el.getAttribute('data-filter-agency') === curAgency);
    });
  }

  if (searchInput) {
    searchInput.addEventListener('input', function () {
      if (entries.length && tabBar) activateTab('tab-episodes', false);
      applyScholarFilters(true);
    });
  }
  if (searchForm) {
    searchForm.addEventListener('submit', function (e) {
      if (entries.length) {
        e.preventDefault();
        if (tabBar) activateTab('tab-episodes', false);
        applyScholarFilters(true);
      } else if (searchInput && searchInput.value.trim()) {
        e.preventDefault();
        var root = searchForm.getAttribute('data-home-href') || './index.html';
        window.location.href = root + '?q=' + encodeURIComponent(searchInput.value.trim());
      } else {
        e.preventDefault();
      }
    });
  }
  if (clearBtn) {
    clearBtn.addEventListener('click', function () {
      if (searchInput) { searchInput.value = ''; searchInput.focus(); }
      applyScholarFilters(true);
    });
  }
  document.addEventListener('click', function (e) {
    var gp = e.target.closest('[data-go-page]');
    if (gp && !gp.disabled) {
      e.preventDefault();
      curPage = parseInt(gp.getAttribute('data-go-page'), 10) || 1;
      applyScholarFilters(false);
      window.scrollTo(0, 0);
      return;
    }
    var ta = e.target.closest('[data-toggle-all]');
    if (ta) {
      e.preventDefault();
      showAll = ta.getAttribute('data-toggle-all') === '1';
      curPage = 1;
      applyScholarFilters(false);
      window.scrollTo(0, 0);
      return;
    }
    var sf = e.target.closest('[data-filter-season]');
    if (sf && entries.length) {
      e.preventDefault();
      curSeason = sf.getAttribute('data-filter-season');
      if (tabBar) activateTab('tab-episodes', false);
      applyScholarFilters(true);
      setRail(false);
      window.scrollTo(0, 0);
      return;
    }
    var af = e.target.closest('[data-filter-agency]');
    if (af && entries.length) {
      e.preventDefault();
      curAgency = af.getAttribute('data-filter-agency');
      if (tabBar) activateTab('tab-episodes', false);
      applyScholarFilters(true);
      setRail(false);
      window.scrollTo(0, 0);
      return;
    }
    var rst = e.target.closest('[data-reset-filters]');
    if (rst) {
      e.preventDefault();
      curSeason = 'ALL';
      curAgency = 'ALL';
      showAll = false;
      if (searchInput) searchInput.value = '';
      applyScholarFilters(true);
    }
  });

  if (entries.length) {
    var usp = new URLSearchParams(window.location.search);
    var qp = usp.get('q');
    var sp = usp.get('season');
    var ap = usp.get('agency');
    if (qp && searchInput) searchInput.value = qp;
    if (sp) {
      curSeason = sp;
      var stree = document.querySelector('[data-season-tree="' + sp.replace(/"/g, '') + '"]');
      if (stree) stree.open = true;
    }
    if (ap) curAgency = ap;
    applyScholarFilters(true);
  }

  // Instant keyboard navigation: / focuses search, Esc clears/closes, [ and ] jump prev/next episode
  document.addEventListener('keydown', function (e) {
    var tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : '';
    var inField = tag === 'input' || tag === 'textarea' || tag === 'select' || (e.target && e.target.isContentEditable);
    if (e.key === 'Escape') {
      setRail(false);
      if (searchInput && document.activeElement === searchInput) {
        if (searchInput.value) {
          searchInput.value = '';
          applyScholarFilters(true);
        }
        searchInput.blur();
      }
      return;
    }
    if (inField || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === '/' && searchInput) {
      e.preventDefault();
      searchInput.focus();
      searchInput.select();
    } else if (e.key === '[') {
      var prevLink = document.querySelector('[data-prev-ep]');
      if (prevLink && prevLink.href) window.location.href = prevLink.href;
    } else if (e.key === ']') {
      var nextLink = document.querySelector('[data-next-ep]');
      if (nextLink && nextLink.href) window.location.href = nextLink.href;
    }
  });

  // Auto-activate scheduled YouTube episodes the exact minute publish_at arrives
  (function () {
    var nowMs = Date.now();
    document.querySelectorAll('[data-yt-scheduled]').forEach(function (el) {
      var pa = el.getAttribute('data-publish-at') || '';
      var vid = el.getAttribute('data-yt-id') || '';
      if (!pa || !vid) return;
      var ts = Date.parse(pa);
      if (!isNaN(ts) && nowMs >= ts) {
        var a = document.createElement('a');
        a.className = 'action-watch';
        a.href = 'https://www.youtube.com/watch?v=' + encodeURIComponent(vid);
        a.target = '_blank';
        a.rel = 'noopener noreferrer';
        a.textContent = '▶ Watch on YouTube ↗';
        el.replaceWith(a);
      }
    });
    document.querySelectorAll('[data-yt-foot-pill]').forEach(function (el) {
      var pa = el.getAttribute('data-publish-at') || '';
      var lbl = el.getAttribute('data-label') || '';
      var pd = el.getAttribute('data-pub-date') || '';
      var ts = Date.parse(pa);
      if (pa && !isNaN(ts) && nowMs >= ts && lbl && pd) {
        el.textContent = lbl + ' · Published ' + pd;
      }
    });
    document.querySelectorAll('[data-yt-video-card]').forEach(function (card) {
      var pa = card.getAttribute('data-publish-at') || '';
      var vid = card.getAttribute('data-yt-id') || '';
      var title = card.getAttribute('data-yt-title') || 'Episode';
      var pd = card.getAttribute('data-pub-date') || '';
      var ts = Date.parse(pa);
      if (pa && vid && !isNaN(ts) && nowMs >= ts) {
        var h2 = card.querySelector('.card-head h2');
        var ext = card.querySelector('.watch-ext-link');
        var wrap = card.querySelector('.video-wrap');
        if (h2) h2.textContent = 'Watch Episode' + (pd ? ' · Published ' + pd : '');
        if (ext) {
          ext.href = 'https://www.youtube.com/watch?v=' + encodeURIComponent(vid);
          ext.textContent = '▶ Watch on YouTube ↗';
          ext.classList.add('is-watch');
        }
        if (wrap) {
          wrap.innerHTML = '<iframe src="https://www.youtube-nocookie.com/embed/' + encodeURIComponent(vid) + '" title="' + title.replace(/"/g, '&quot;') + '" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" allowfullscreen></iframe>';
        }
      }
    });
  })();

  document.addEventListener('click', function (e) {
    var btn = e.target.closest('[data-copy-email]');
    if (!btn) return;
    var email = btn.getAttribute('data-copy-email');
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(email).then(function () {
        var orig = btn.textContent;
        btn.textContent = 'Copied ✓';
        setTimeout(function () { btn.textContent = orig; }, 1600);
      });
    }
  });
})();
</script>"""


def esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def slugify_cat(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def parse_publish_at_utc(iso_str: str):
    s = str(iso_str or "").strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)
    except Exception:
        return None


def is_scheduled_future(iso_str: str) -> bool:
    dt_utc = parse_publish_at_utc(iso_str)
    if not dt_utc:
        return False
    return dt_utc > datetime.now(timezone.utc)


def format_ist_label(iso_str: str) -> str:
    dt_utc = parse_publish_at_utc(iso_str)
    if not dt_utc:
        return ""
    ist = dt_utc + timedelta(hours=5, minutes=30)
    hour12 = ist.hour % 12 or 12
    ampm = "AM" if ist.hour < 12 else "PM"
    return f"{ist.strftime('%b %d')} · {hour12}:{ist.minute:02d} {ampm} IST"


def render_series_nav_pills(rel_root: str, active_series: str, counts: Dict[str, int]) -> str:
    items = [
        ("portal", "All Series", f"{rel_root}index.html", ""),
        ("main", f"What Actually Stops India ({counts['main']})", f"{rel_root}series/index.html", ""),
        ("population", f"Population ({counts['population']})", f"{rel_root}population/index.html", "is-pop"),
        ("emigration", f"Emigration ({counts['emigration']})", f"{rel_root}emigration/index.html", "is-emig"),
    ]
    out = []
    for key, label, href, cls in items:
        cur = " is-current" if active_series == key else ""
        extra = f" {cls}" if cls else ""
        out.append(f'<a class="gs-series-pill{extra}{cur}" href="{esc(href)}">{esc(label)}</a>')
    return f'<nav class="gs-series-nav" aria-label="Documentary series">{"".join(out)}</nav>'


def render_left_rail(
    site: Dict[str, Any],
    episodes: List[Dict[str, Any]],
    sources: List[Dict[str, Any]],
    series_cfg: Dict[str, Any],
    *,
    rel_root: str,
    active_key: str,
    active_season: str = "",
) -> str:
    portal_href = f"{rel_root}index.html"
    series_home_href = f"{rel_root}{series_cfg['index_rel']}"
    sources_href = f"{rel_root}sources.html"
    standards_href = f"{rel_root}standards.html"
    email = site["contact_email"]
    is_series_home = active_key == f"series:{series_cfg['key']}"
    ep_dir_rel = f"{rel_root}{series_cfg['ep_dir_rel']}"

    seasons_raw: Dict[str, List[Dict[str, Any]]] = {}
    for ep in episodes:
        sid = str(ep.get("season_id") or "S00")
        seasons_raw.setdefault(sid, []).append(ep)

    seasons: Dict[str, List[Dict[str, Any]]] = OrderedDict()
    for sid in series_cfg["season_order"]:
        if sid in seasons_raw:
            seasons[sid] = seasons_raw[sid]
    for sid, eps in seasons_raw.items():
        if sid not in seasons:
            seasons[sid] = eps

    season_trees: List[str] = []
    for sid, eps in seasons.items():
        gname = str(eps[0].get("group") or sid)
        is_open = "open" if (active_season == sid or len(seasons) <= 4) else ""
        ep_items: List[str] = []
        for ep in eps:
            ep_href = f"{ep_dir_rel}/{ep['id']}.html"
            is_cur = active_key == f"ep:{series_cfg['key']}:{ep['id']}"
            ep_code = str(ep.get("ep_code") or ep.get("label") or f"EP {ep['number']}")
            ep_items.append(
                f'<li><a class="{"is-active" if is_cur else ""}" href="{esc(ep_href)}" title="{esc(ep_code)}: {esc(ep["title"])}">'
                f'<span class="tree-ep-code">{esc(ep_code)}</span><span class="ep-t-text">{esc(ep["title"])}</span></a></li>'
            )
        filter_btn = (
            f'<button type="button" class="facet-link" data-filter-season="{esc(sid)}" data-topic-name="{esc(gname)}" style="padding:3px 5px;margin-bottom:3px;font-size:11.8px;color:var(--link);">Filter: {esc(gname)} ({len(eps)})</button>'
            if (is_series_home and len(seasons) > 1)
            else ""
        )
        season_trees.append(
            f"""          <details class="rail-tree" data-season-tree="{esc(sid)}" {is_open}>
            <summary><span><span class="tree-chev">▸</span> {esc(gname)}</span><span class="facet-cnt">{len(eps)}</span></summary>
            <ul class="tree-children">
              {f'<li>{filter_btn}</li>' if filter_btn else ''}
              {''.join(ep_items)}
            </ul>
          </details>"""
        )

    ag_counts: Counter = Counter()
    for ep in episodes:
        for s in ep.get("sources") or []:
            if s["agency"] != "Survey of India":
                ag_counts[s["agency"]] += 1

    agency_lis: List[str] = []
    if is_series_home:
        agency_lis.append(
            f'<li><button type="button" class="facet-link is-active" data-filter-agency="ALL"><span>All archives</span><span class="facet-cnt">{len(episodes)}</span></button></li>'
        )
        for ag, cnt in ag_counts.most_common(10):
            agency_lis.append(
                f'<li><button type="button" class="facet-link" data-filter-agency="{esc(ag)}"><span>{esc(ag)}</span><span class="facet-cnt">{cnt}</span></button></li>'
            )
    else:
        for ag, cnt in ag_counts.most_common(8):
            agency_lis.append(
                f'<li><a class="facet-link" href="{esc(series_home_href)}?q={esc(ag)}"><span>{esc(ag)}</span><span class="facet-cnt">{cnt}</span></a></li>'
            )

    all_ep_ctrl = (
        f'<button type="button" class="facet-link is-active" data-filter-season="ALL"><span>All episodes</span><span class="facet-cnt">{len(episodes)}</span></button>'
        if is_series_home
        else f'<a class="facet-link" href="{esc(series_home_href)}"><span>All episodes</span><span class="facet-cnt">{len(episodes)}</span></a>'
    )

    return f"""    <aside class="gs-rail" aria-label="Series archive navigation and filters">
      <button type="button" class="gs-rail-close" data-rail-close>✕ Close</button>

      <div class="rail-card">
        <div class="rail-card-head">Series Hierarchy</div>
        <div class="rail-card-body">
          <ul class="facet-list">
            <li><a class="facet-link" href="{esc(portal_href)}"><span>← All 3 Series (Home)</span></a></li>
            <li><a class="facet-link {'is-active' if series_cfg['key']=='main' else ''}" href="{esc(rel_root)}series/index.html"><span>1. What Actually Stops India</span></a></li>
            <li><a class="facet-link {'is-active' if series_cfg['key']=='population' else ''}" href="{esc(rel_root)}population/index.html"><span>2. Population Story</span></a></li>
            <li><a class="facet-link {'is-active' if series_cfg['key']=='emigration' else ''}" href="{esc(rel_root)}emigration/index.html"><span>3. India Beyond Borders</span></a></li>
          </ul>
        </div>
      </div>

      <div class="rail-card">
        <div class="rail-card-head">{esc(series_cfg['rail_heading'])}</div>
        <div class="rail-card-body">
          <ul class="facet-list" style="margin-bottom:4px;">
            <li>{all_ep_ctrl}</li>
          </ul>
{chr(10).join(season_trees)}
        </div>
      </div>

      <div class="rail-card">
        <div class="rail-card-head">Primary Archives</div>
        <div class="rail-card-body">
          <details class="rail-tree">
            <summary><span><span class="tree-chev">▸</span> Filter by archive</span><span class="facet-cnt">{len(ag_counts)}</span></summary>
            <ul class="facet-list" style="margin-top:4px;">
              {''.join(agency_lis)}
            </ul>
          </details>
        </div>
      </div>

      <div class="rail-card">
        <div class="rail-card-head">Reference &amp; Policy</div>
        <div class="rail-card-body">
          <ul class="facet-list">
            <li><a class="facet-link {'is-active' if active_key == 'sources' else ''}" href="{esc(sources_href)}"><span>Official Data Portals</span><span class="facet-cnt">{len(sources)}</span></a></li>
            <li><a class="facet-link {'is-active' if active_key == 'standards' else ''}" href="{esc(standards_href)}"><span>Standards &amp; Privacy</span><span class="facet-cnt">4</span></a></li>
            <li><a class="facet-link" href="{esc(standards_href)}#licensing"><span>Media Licensing &amp; Maps</span></a></li>
            <li><a class="facet-link" href="{esc(standards_href)}#complaints" style="color:var(--alert-ink);font-weight:600;"><span>Complaints &amp; Corrections</span></a></li>
          </ul>
        </div>
      </div>

      <div class="rail-complaints" aria-label="Complaints and Right of Reply">
        <p class="rail-complaints-title">Complaints &amp; Right of Reply</p>
        <p>Report errors, missing credits, or submit an official response:</p>
        <a class="rail-email-link" href="mailto:{esc(email)}">{esc(email)}</a>
        <div class="rail-comp-btns">
          <button type="button" class="mini-btn" data-copy-email="{esc(email)}">Copy Email</button>
          <a class="mini-btn" href="{esc(standards_href)}#complaints">Policy →</a>
        </div>
      </div>
    </aside>"""


def render_shell(
    site: Dict[str, Any],
    episodes: List[Dict[str, Any]],
    sources: List[Dict[str, Any]],
    series_cfg: Dict[str, Any],
    series_counts: Dict[str, int],
    *,
    title: str,
    description: str,
    canonical_path: str,
    rel_root: str,
    active_key: str,
    active_season: str,
    section_label: str,
    stats_text: str,
    tabs_html: str,
    main_html: str,
    with_rail: bool = True,
    sub_extra_html: str = "",
) -> str:
    full_title = title if site["name"] in title else f"{title} | {site['name']}"
    canonical_url = site["base_url"].rstrip("/") + canonical_path
    portal_href = f"{rel_root}index.html"
    series_home_href = f"{rel_root}{series_cfg['index_rel']}"
    sources_href = f"{rel_root}sources.html"
    standards_href = f"{rel_root}standards.html"
    email = site["contact_email"]
    yt_url = str(site.get("youtube_channel_url") or "").strip()
    yt_link = (
        f'<a class="gs-util-link" href="{esc(yt_url)}" target="_blank" rel="noopener noreferrer">YouTube ↗</a>'
        if yt_url
        else ""
    )

    search_block = (
        f"""      <form class="gs-search-form" data-gs-search-form data-home-href="{esc(series_home_href)}" role="search">
        <input type="search" class="gs-search-input" placeholder="{esc(series_cfg['search_placeholder'])}" aria-label="Search episodes and sources" data-gs-search />
        <button type="button" class="gs-search-clear" data-gs-clear aria-label="Clear search">✕</button>
        <button type="submit" class="gs-search-btn">Search</button>
      </form>"""
        if with_rail
        else render_series_nav_pills(rel_root, active_series="portal" if active_key == "portal" else series_cfg["key"], counts=series_counts)
    )

    controls_inner = f"{tabs_html}\n        {sub_extra_html}".strip()
    controls_html = f'<div class="gs-sub-controls">{controls_inner}</div>' if controls_inner else ""

    subbar_html = (
        f"""  <div class="gs-subbar">
    <div class="gs-subbar-inner">
      <div class="gs-sub-left">
        <button type="button" class="gs-menu-btn" data-rail-open>☰ Index</button>
        <p class="gs-section-title">{esc(section_label)}</p>
      </div>
      <div class="gs-sub-right">
        <span class="gs-result-stats" data-result-stats>{esc(stats_text)}</span>
        {controls_html}
      </div>
    </div>
  </div>"""
        if with_rail
        else ""
    )

    body_layout = (
        f"""  <div class="gs-layout">
{render_left_rail(site, episodes, sources, series_cfg, rel_root=rel_root, active_key=active_key, active_season=active_season)}

    <main class="gs-main">
{main_html}
    </main>
  </div>"""
        if with_rail
        else f"""  <main class="portal-wrap">
{main_html}
  </main>"""
    )

    theme_cls = "theme-portal" if not with_rail else f"theme-{series_cfg['key']}"
    if active_key in ("sources", "standards"):
        theme_cls = "theme-portal"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{esc(full_title)}</title>
  <meta name="description" content="{esc(description)}" />
  <link rel="canonical" href="{esc(canonical_url)}" />
  <link rel="icon" type="image/svg+xml" href="{esc(rel_root)}assets/favicon.svg" />
  <meta property="og:type" content="website" />
  <meta property="og:title" content="{esc(full_title)}" />
  <meta property="og:description" content="{esc(description)}" />
  <meta property="og:url" content="{esc(canonical_url)}" />
  <link rel="stylesheet" href="{esc(rel_root)}assets/style.css" />
</head>
<body class="{esc(theme_cls)}">
  <div class="rail-backdrop" data-rail-backdrop></div>

  <header class="gs-topbar" id="top">
    <div class="gs-topbar-inner{' is-portal' if not with_rail else ''}">
      <a class="gs-brand" href="{esc(portal_href)}">
        <span class="gs-brand-name">What Actually Stops <span>India</span></span>
        <span class="gs-brand-sub">{esc(site['domain'])}</span>
      </a>

{search_block}

      <nav class="gs-top-utils" aria-label="Secondary">
        <a class="gs-util-link" href="{esc(sources_href)}">Portals</a>
        <a class="gs-util-link" href="{esc(standards_href)}">Standards</a>
        {yt_link}
        <a class="gs-complaint-pill" href="{esc(standards_href)}#complaints">Corrections</a>
      </nav>
    </div>
  </header>

{subbar_html}

{body_layout}

  <footer class="gs-footer{' is-portal' if not with_rail else ''}">
    <div class="gs-footer-inner{' is-portal' if not with_rail else ''}">
      <span><strong>{esc(site['name'])}</strong> · {esc(site['domain'])} · Cookieless static reference archive accompanying our documentary series</span>
      <span>
        <a href="{esc(portal_href)}">All 3 Series</a> ·
        <a href="{esc(standards_href)}#notice">Legal Notice</a> ·
        <a href="{esc(standards_href)}#privacy">Privacy</a> ·
        <a class="footer-alert" href="mailto:{esc(email)}">Complaints &amp; Corrections: {esc(email)}</a>
      </span>
    </div>
  </footer>

  {SCHOLAR_JS}
</body>
</html>
"""


def render_complaints_strip(site: Dict[str, Any], rel_root: str, subject: str = "") -> str:
    email = site["contact_email"]
    mailto = f"mailto:{email}" + (f"?subject={esc(subject).replace(' ', '%20')}" if subject else "")
    return f"""      <div class="complaints-strip" role="note" aria-label="Corrections and Right of Reply">
        <span class="complaints-strip-text">
          <strong>Corrections &amp; Right of Reply:</strong> Report factual errors, missing credits, or official institutional replies:
        </span>
        <span class="complaints-strip-actions">
          <a class="email-chip" href="{mailto}">{esc(email)}</a>
          <button type="button" class="copy-chip" data-copy-email="{esc(email)}">Copy</button>
          <a href="{esc(rel_root)}standards.html#complaints" style="font-size:11.2px;color:var(--alert-ink);font-weight:600;">Policy →</a>
        </span>
      </div>"""


def render_complaints_full_desk(site: Dict[str, Any], ep_title: str = "") -> str:
    email = site["contact_email"]
    subj = f"Complaint / Correction: {ep_title}" if ep_title else "Complaint / Correction: What Actually Stops India"
    mailto = f"mailto:{email}?subject={esc(subj).replace(' ', '%20')}"
    heading = f"Complaints, Corrections &amp; Right of Reply: {esc(ep_title)}" if ep_title else "Complaints, Corrections &amp; Right of Reply Desk"
    return f"""      <div class="complaints-desk-full">
        <h2>{heading}</h2>
        <p>Accuracy, transparent Creative Commons attribution, and documented institutional replies are core standards across all three documentary series. Send any complaint, factual error report, attribution inquiry, or formal Right of Reply to:</p>
        <div class="complaints-strip-actions" style="margin:8px 0 10px;">
          <a class="email-chip" href="{mailto}" style="font-size:13px;padding:5px 12px;">{esc(email)}</a>
          <button type="button" class="copy-chip" data-copy-email="{esc(email)}" style="padding:5px 10px;">Copy Email</button>
        </div>
        <ul class="gs-list">
          <li><strong>Series, episode &amp; timestamp:</strong> Specify the documentary series, episode code, and exact timestamp or figure.</li>
          <li><strong>Primary record:</strong> Attach or link the official public record, statute, or dataset supporting the update.</li>
          <li><strong>Right of Reply:</strong> Formal institutional responses are reviewed promptly and appended with date stamps.</li>
          <li><strong>Attribution, copyright &amp; 72-hour response:</strong> Flag any missing or inaccurate credit, license link, or takedown inquiry; verified attribution and factual correction notices are reviewed and updated within 72 hours.</li>
        </ul>
      </div>"""


def render_sources_tables(sources: List[Dict[str, Any]]) -> str:
    grouped: Dict[str, List[Dict[str, Any]]] = OrderedDict()
    for s in sources:
        grouped.setdefault(str(s.get("category") or "Official Repositories"), []).append(s)

    blocks: List[str] = []
    for cat, items in grouped.items():
        rows = "\n".join(
            f"""            <tr>
              <td style="width:36%;"><strong>{esc(x['agency'])}</strong></td>
              <td>{esc(x['scope'])}</td>
              <td style="width:12%;text-align:right;white-space:nowrap;"><a href="{esc(x['url'])}" target="_blank" rel="noopener noreferrer">Portal ↗</a></td>
            </tr>"""
            for x in items
        )
        blocks.append(
            f"""        <div class="card-wrap" id="cat-{esc(slugify_cat(cat))}">
          <div class="card-head"><h2>{esc(cat)}</h2><span>{len(items)} portals</span></div>
          <table class="gs-table">
            <thead><tr><th>Agency / Repository</th><th>Primary Scope</th><th style="text-align:right;">Link</th></tr></thead>
            <tbody>
{rows}
            </tbody>
          </table>
        </div>"""
        )
    return "\n".join(blocks)


def render_standards_blocks(site: Dict[str, Any]) -> str:
    return f"""      <div class="grid-2-dense">
        <div class="card-wrap" id="notice" style="margin-bottom:0;">
          <div class="card-head"><h3>Standard Legal &amp; Editorial Notice</h3><span>All 3 series</span></div>
          <div class="card-body">
            <p style="margin:0 0 8px;color:var(--ink-2);">{esc(site['disclaimer_p1'])}</p>
            <p style="margin:0;color:var(--ink-2);">{esc(site['disclaimer_p2'])}</p>
          </div>
        </div>
        <div class="card-wrap" id="method" style="margin-bottom:0;">
          <div class="card-head"><h3>Editorial Method</h3><span>4 core rules</span></div>
          <div class="card-body">
            <ul class="gs-list">
              <li><strong>Primary records first:</strong> Figures derive from published ministries, censuses, courts, statutory auditors, and peer-reviewed studies linked per episode.</li>
              <li><strong>Systems over personalities:</strong> Analysis focuses on statutory rules, staffing ratios, budgets, and historical institutions rather than partisan slogans.</li>
              <li><strong>Sub-judice hygiene:</strong> Ongoing proceedings are distinguished from adjudicated records, noting subsequent appeals or acquittals.</li>
              <li><strong>Minor &amp; victim privacy:</strong> Identifying details of minors or vulnerable crime victims are never published.</li>
            </ul>
          </div>
        </div>
        <div class="card-wrap" id="licensing" style="margin-bottom:0;">
          <div class="card-head"><h3>Media Licensing, Fair Dealing &amp; Cartography</h3><span>Attribution</span></div>
          <div class="card-body">
            <p style="margin:0 0 8px;color:var(--ink-2);">Third-party photographs, archival films, and documents used across episodes are Public Domain, Creative Commons, or Official Government Records (GODL-India), with title, author, source link, and license link archived per episode.</p>
            <p style="margin:0 0 8px;color:var(--ink-2);">Where brief documentary or news excerpts appear for critical commentary or reporting of current events, they are cited under applicable Fair Dealing / Fair Use provisions (Indian Copyright Act s.52(1)(a)(iii), UK CDPA s.30, and 17 U.S.C. §107).</p>
            <p style="margin:0;color:var(--ink-2);">Maps of India follow official Survey of India external boundaries. Data graphics, editorial illustrations, and cartographic animations are original studio works.</p>
          </div>
        </div>
        <div class="card-wrap" id="privacy" style="margin-bottom:0;">
          <div class="card-head"><h3>Cookieless Privacy Notice</h3><span>Zero trackers</span></div>
          <div class="card-body">
            <p style="margin:0 0 8px;color:var(--ink-2);">This website is a static reference publication. It sets <strong>no cookies</strong>, loads <strong>no third-party analytics or ad scripts</strong>, self-hosts fonts locally, and collects no visitor data. Published episode pages embed video via YouTube's privacy-enhanced domain (<code>youtube-nocookie.com</code>).</p>
            <p style="margin:0;color:var(--ink-2);">Emails sent to <a href="mailto:{esc(site['contact_email'])}">{esc(site['contact_email'])}</a> are used solely to review complaints, corrections, attribution inquiries, or institutional replies.</p>
          </div>
        </div>
      </div>"""


def render_portal_home(
    site: Dict[str, Any],
    series1_eps: List[Dict[str, Any]],
    pop_eps: List[Dict[str, Any]],
    emig_eps: List[Dict[str, Any]],
    sources: List[Dict[str, Any]],
    series1_cfg: Dict[str, Any],
    series_counts: Dict[str, int],
) -> str:
    series1_thumb = "./assets/thumbs/ep00_v2.jpg"
    pop_thumb = "./assets/thumbs/series_population_cover.jpg" if (ASSETS_DIR / "thumbs/series_population_cover.jpg").exists() else series1_thumb
    emig_thumb = "./assets/thumbs/series_emigration_cover.jpg" if (ASSETS_DIR / "thumbs/series_emigration_cover.jpg").exists() else series1_thumb
    series_playlist_url = "https://www.youtube.com/playlist?list=PLYdaXmy69OxA"

    total_eps = len(series1_eps) + len(pop_eps) + len(emig_eps)
    tot_citations = sum(len(e.get("sources") or []) + len(e.get("references") or []) for e in series1_eps + pop_eps + emig_eps)
    email = site["contact_email"]

    # Partition Series I live vs scheduled episodes for the focused command table
    live_eps = [e for e in series1_eps if str(e.get("youtube_id") or "").strip() and not is_scheduled_future(str(e.get("publish_at") or ""))]
    sched_eps = [e for e in series1_eps if str(e.get("youtube_id") or "").strip() and is_scheduled_future(str(e.get("publish_at") or ""))]

    def _dense_ep_li(ep: Dict[str, Any], ep_prefix: str, is_sched_row: bool = False) -> str:
        code = str(ep.get("ep_code") or ep.get("label") or f"EP {ep['number']}")
        href = f"{ep_prefix}/{ep['id']}.html"
        refs = len(ep.get("sources") or []) + len(ep.get("references") or [])
        yt_id = str(ep.get("youtube_id") or "").strip()
        publish_at = str(ep.get("publish_at") or "").strip()
        rt = str(ep.get("runtime") or "").strip()
        if yt_id and not is_sched_row:
            right_action = f'<a class="dense-watch-pill" href="https://www.youtube.com/watch?v={esc(yt_id)}" target="_blank" rel="noopener noreferrer">▶ Watch ↗</a>'
        elif yt_id and is_sched_row:
            ist_short = format_ist_label(publish_at).replace(" IST", "")
            right_action = f'<span class="dense-sched-pill" data-yt-scheduled data-yt-id="{esc(yt_id)}" data-publish-at="{esc(publish_at)}">{esc(ist_short)}</span>'
        else:
            right_action = f'<span>{refs} refs</span>'
        meta_txt = f'<span>{esc(rt)}</span>' if rt and yt_id else (f'<span>{refs} refs</span>' if yt_id else '')
        return (
            f'            <li class="dense-ep-row">'
            f'<span class="dense-ep-code">{esc(code)}</span>'
            f'<a class="dense-ep-title" href="{esc(href)}" title="{esc(ep["title"])}">{esc(ep["title"])}</a>'
            f'<span class="dense-ep-right">{meta_txt}{right_action}</span>'
            f'</li>'
        )

    live_rows_html = "\n".join(_dense_ep_li(e, "./episodes", is_sched_row=False) for e in live_eps)
    sched_rows_html = "\n".join(_dense_ep_li(e, "./episodes", is_sched_row=True) for e in sched_eps)
    pop_rows_html = "\n".join(_dense_ep_li(e, "./population/episodes") for e in pop_eps)
    emig_rows_html = "\n".join(_dense_ep_li(e, "./emigration/episodes") for e in emig_eps)

    # Compact topic chips for Series I collapsible domain filter
    season_counts: Counter = Counter(e["season_id"] for e in series1_eps)
    season_names: Dict[str, str] = {}
    for e in series1_eps:
        season_names.setdefault(e["season_id"], e.get("season_short") or e["season_id"])
    topic_chips = "\n".join(
        f'              <a class="topic-chip" href="./series/index.html?season={esc(sid)}">{esc(season_names[sid])} <b>({season_counts[sid]})</b></a>'
        for sid in SERIES1_SEASON_ORDER
        if sid in season_counts
    )

    # Compact agency preview inside Data Portals fold
    top_agencies = ", ".join(esc(s["agency"]) for s in sources[:8])

    main_html = f"""      <section class="portal-mast">
        <div class="portal-mast-row">
          <div class="portal-mast-left">
            <h1>Documentary Reference Archive</h1>
            <div class="portal-kpi-strip" aria-label="Archive summary">
              <span class="portal-kpi is-live">{len(live_eps)} Live</span>
              <span class="portal-kpi">{len(sched_eps)} Scheduled</span>
              <span class="portal-kpi">3 Series</span>
              <span class="portal-kpi">{total_eps} Dossiers</span>
              <span class="portal-kpi">{tot_citations:,} Citations</span>
              <span class="portal-kpi">Cookieless</span>
            </div>
          </div>
          <div class="portal-mast-right">
            <a class="portal-yt-btn" href="{esc(series_playlist_url)}" target="_blank" rel="noopener noreferrer">▶ Full Series Playlist ↗</a>
          </div>
        </div>
        <details class="mast-about-fold">
          <summary>About this archive &amp; scope</summary>
          <p>Three independent, hierarchically separated companion archives indexing official Indian datasets, statutory audits, primary historical records, and Creative Commons attributions. Zero cookies, zero trackers.</p>
        </details>
      </section>

      <section class="series-portal-grid" aria-label="Documentary series">
        <article class="series-block is-main">
          <div class="series-block-head">
            <span>Series I · Governance</span>
            <span class="series-block-count-inline">{len(series1_eps)} Episodes</span>
          </div>
          <a class="series-block-thumb" href="./series/index.html">
            <img src="{esc(series1_thumb)}" alt="What Actually Stops India" />
            <span class="series-block-span">Trailer + EP 01–51</span>
          </a>
          <div class="series-block-body">
            <h2 class="series-block-title"><a href="./series/index.html">What Actually Stops India</a></h2>
            <p class="series-block-oneliner">Written rules, budgets, courts &amp; working Indian proofs.</p>
            <div class="series-block-cta-row">
              <span class="series-block-cta-links">
                <a class="series-open-link" href="./series/index.html">Index ({len(series1_eps)}) →</a>
                <a class="series-pl-chip" href="{esc(series_playlist_url)}" target="_blank" rel="noopener noreferrer">▶ Playlist ↗</a>
              </span>
              <span class="series-block-status">{len(live_eps)} live · {len(sched_eps)} queued</span>
            </div>
          </div>
          <details class="compact-fold">
            <summary><span class="cf-left">Scope &amp; archives</span><span class="cf-meta">12 domains</span></summary>
            <div class="compact-fold-body">
              <p>Empirical audits of written rules, municipal budgets, staffing ratios, court dockets, and working Indian institutional proofs across twelve thematic domains.</p>
              <table class="series-meta-table"><tbody>
                <tr><td class="m-k">Archives</td><td class="m-v">MoRTH, NJDG, CAG, RBI, ISRO, NFHS, Supreme Court</td></tr>
                <tr><td class="m-k">Structure</td><td class="m-v">52 searchable dossiers · Topic &amp; agency filters</td></tr>
              </tbody></table>
            </div>
          </details>
        </article>

        <article class="series-block is-population">
          <div class="series-block-head">
            <span>Series II · Demography</span>
            <span class="series-block-count-inline">{len(pop_eps)} Parts</span>
          </div>
          <a class="series-block-thumb" href="./population/index.html">
            <img src="{esc(pop_thumb)}" alt="India: The 1.5 Billion Story" />
            <span class="series-block-span">1921–2062 · {len(pop_eps)} Parts</span>
          </a>
          <div class="series-block-body">
            <h2 class="series-block-title"><a href="./population/index.html">India: The 1.5 Billion Story</a></h2>
            <p class="series-block-oneliner">Sub-replacement fertility, 1976, delimitation &amp; ageing.</p>
            <div class="series-block-cta-row">
              <a class="series-open-link" href="./population/index.html">Index ({len(pop_eps)}) →</a>
              <span class="series-block-status">Parts 1–{len(pop_eps)}</span>
            </div>
          </div>
          <details class="compact-fold">
            <summary><span class="cf-left">Scope &amp; archives</span><span class="cf-meta">115 sections</span></summary>
            <div class="compact-fold-body">
              <p>Demographic analysis of below-replacement fertility, 1976 Emergency sterilisations, delimitation, Census 2027, 456M internal migrants, and ageing before wealth.</p>
              <table class="series-meta-table"><tbody>
                <tr><td class="m-k">Archives</td><td class="m-v">Census of India, NFHS-5, SRS, Shah Commission, UN WPP</td></tr>
                <tr><td class="m-k">Structure</td><td class="m-v">{len(pop_eps)} thematic dossiers · 115 indexed outline sections</td></tr>
              </tbody></table>
            </div>
          </details>
        </article>

        <article class="series-block is-emigration">
          <div class="series-block-head">
            <span>Series III · Diaspora</span>
            <span class="series-block-count-inline">{len([e for e in emig_eps if e.get("id") != "ep00"])} Parts + Prologue</span>
          </div>
          <a class="series-block-thumb" href="./emigration/index.html">
            <img src="{esc(emig_thumb)}" alt="India Beyond Borders: History of Indian Emigration" />
            <span class="series-block-span">200 BCE–2050 · Prologue + Parts 01–{len([e for e in emig_eps if e.get("id") != "ep00"])}</span>
          </a>
          <div class="series-block-body">
            <h2 class="series-block-title"><a href="./emigration/index.html">India Beyond Borders</a></h2>
            <p class="series-block-oneliner">2,000 years of Indian mobility: trade, indenture, Gulf &amp; 2050.</p>
            <div class="series-block-cta-row">
              <a class="series-open-link" href="./emigration/index.html">Index ({len(emig_eps)}) →</a>
              <span class="series-block-status">4 eras · Prologue + Parts 1–{len([e for e in emig_eps if e.get("id") != "ep00"])}</span>
            </div>
          </div>
          <details class="compact-fold">
            <summary><span class="cf-left">Scope &amp; archives</span><span class="cf-meta">{sum(int(e.get("scene_count", 0)) for e in emig_eps)} sections</span></summary>
            <div class="compact-fold-body">
              <p>Two thousand years of subcontinental mobility across four eras: Indo-Roman trade, indenture, colonial colour bars, post-war Britain, the Gulf, 1965 America, post-COVID rate shocks, and 2050.</p>
              <table class="series-meta-table"><tbody>
                <tr><td class="m-k">Archives</td><td class="m-v">MEA, RBI, UN DESA, USCIS, UK ONS, IRCC, British Library</td></tr>
                <tr><td class="m-k">Structure</td><td class="m-v">{len(emig_eps)} dossiers (Prologue + 4 historical eras) · {sum(int(e.get("scene_count", 0)) for e in emig_eps)} sections</td></tr>
              </tbody></table>
            </div>
          </details>
        </article>
      </section>

      <section class="portal-dense-grid" aria-label="Live episodes, series directories and reference desk">
        <div class="dense-panel">
          <div class="dense-panel-head">
            <h2>Series I: Live Now ({len(live_eps)})</h2>
            <div class="dense-panel-links">
              <a href="{esc(series_playlist_url)}" target="_blank" rel="noopener noreferrer">YouTube Playlist ↗</a>
              <a href="./series/index.html">All {len(series1_eps)} Dossiers →</a>
            </div>
          </div>
          <ul class="dense-ep-list">
{live_rows_html}
          </ul>
          <details class="compact-fold">
            <summary><span class="cf-left">Upcoming scheduled releases</span><span class="cf-meta">{len(sched_eps)} queued (EP 05–EP 13)</span></summary>
            <ul class="dense-ep-list dense-scroll-list">
{sched_rows_html}
            </ul>
          </details>
          <details class="compact-fold">
            <summary><span class="cf-left">Browse all {len(series1_eps)} dossiers by domain</span><span class="cf-meta">{len(season_counts)} topics</span></summary>
            <div class="compact-fold-body">
              <div class="topic-chip-grid">
{topic_chips}
              </div>
            </div>
          </details>
        </div>

        <div class="portal-col-stack">
          <div class="dense-panel">
            <div class="dense-panel-head">
              <h2>Companion Series Quick Index</h2>
              <div class="dense-panel-links">
                <a href="./population/index.html">Pop ({len(pop_eps)})</a>
                <a href="./emigration/index.html">Emig ({len(emig_eps)})</a>
              </div>
            </div>
            <details class="compact-fold" style="border-top:0;">
              <summary><span class="cf-left">Series II: India: The 1.5 Billion Story</span><span class="cf-meta">{len(pop_eps)} parts</span></summary>
              <ul class="dense-ep-list dense-scroll-list">
{pop_rows_html}
              </ul>
            </details>
            <details class="compact-fold">
              <summary><span class="cf-left">Series III: India Beyond Borders</span><span class="cf-meta">{len(emig_eps)} parts</span></summary>
              <ul class="dense-ep-list dense-scroll-list">
{emig_rows_html}
              </ul>
            </details>
          </div>

          <div class="dense-panel">
            <div class="dense-alert-bar">
              <strong>Corrections &amp; Right of Reply</strong>
              <span class="dense-alert-actions">
                <a href="mailto:{esc(email)}" style="color:var(--alert-ink);font-weight:600;">{esc(email)}</a>
                <button type="button" class="copy-chip" data-copy-email="{esc(email)}" style="padding:1px 6px;font-size:10.4px;">Copy</button>
                <a href="./standards.html#complaints" style="color:var(--alert-ink);font-weight:600;">Log →</a>
              </span>
            </div>
            <details class="compact-fold" style="border-top:0;">
              <summary><span class="cf-left">Official Data Portals</span><span class="cf-meta">{len(sources)} repositories</span></summary>
              <div class="compact-fold-body">
                <p>Sovereign ministries, censuses, judicial registries, and statistical repositories cited across all three series, including {top_agencies}.</p>
                <p><a href="./sources.html">Open full {len(sources)}-portal directory →</a></p>
              </div>
            </details>
            <details class="compact-fold">
              <summary><span class="cf-left">Editorial Method &amp; Media Licensing</span><span class="cf-meta">Standards</span></summary>
              <div class="compact-fold-body">
                <p>Primary-record verification from published ministries, censuses, courts, and statutory audits. Maps follow official Survey of India boundaries; third-party media uses Public Domain, Creative Commons, GODL-India, or Fair Dealing news commentary with 72-hour attribution review.</p>
                <p><a href="./standards.html">Read full editorial standards →</a></p>
              </div>
            </details>
            <details class="compact-fold">
              <summary><span class="cf-left">Legal Notice &amp; Cookieless Privacy</span><span class="cf-meta">Zero trackers</span></summary>
              <div class="compact-fold-body">
                <p>{esc(site['disclaimer_p1'])}</p>
                <p>Static cookieless site: zero analytics scripts, zero ad trackers, self-hosted fonts, and privacy-enhanced YouTube embeds. <a href="./standards.html#notice">Full notice →</a></p>
              </div>
            </details>
          </div>
        </div>
      </section>"""

    return render_shell(
        site,
        series1_eps,
        sources,
        series1_cfg,
        series_counts,
        title=site["name"],
        description="Primary records, episode citations, and attribution archives for What Actually Stops India, India: The 1.5 Billion Story, and India Beyond Borders.",
        canonical_path="/",
        rel_root="./",
        active_key="portal",
        active_season="",
        section_label="Series Portal",
        stats_text=f"3 Documentary Series · {total_eps} Indexed Episodes · Zero Cookies",
        tabs_html="",
        main_html=main_html,
        with_rail=False,
    )


def render_series_index(
    site: Dict[str, Any],
    episodes: List[Dict[str, Any]],
    sources: List[Dict[str, Any]],
    series_cfg: Dict[str, Any],
    series_counts: Dict[str, int],
) -> str:
    rel_root = "../"
    ep_dir_rel = f"{rel_root}{series_cfg['ep_dir_rel']}"
    tot_src = sum(len(e.get("sources") or []) for e in episodes)
    tot_refs = sum(len(e.get("references") or []) for e in episodes)
    tot_cr = sum(len(e.get("credits") or []) for e in episodes)

    tabs_html = f"""        <div class="gs-tabs" role="tablist" data-tab-group="series">
          <button type="button" class="gs-tab is-active" role="tab" aria-selected="true" data-tab-target="tab-episodes">Episodes <span class="gs-tab-cnt">({len(episodes)})</span></button>
          <button type="button" class="gs-tab" role="tab" aria-selected="false" data-tab-target="tab-sources">Data Portals <span class="gs-tab-cnt">({len(sources)})</span></button>
          <button type="button" class="gs-tab" role="tab" aria-selected="false" data-tab-target="tab-standards">Standards</button>
          <button type="button" class="gs-tab is-alert" role="tab" aria-selected="false" data-tab-target="tab-complaints">Complaints</button>
        </div>"""

    entries_html: List[str] = []
    for ep in episodes:
        ep_href = f"{ep_dir_rel}/{ep['id']}.html"
        agencies = [s["agency"] for s in (ep.get("sources") or [])]
        ag_pipe = "|" + "|".join(agencies) + "|"
        outline_txt = " ".join(o.get("headline", "") for o in (ep.get("outline") or []))
        ep_code = str(ep.get("ep_code") or ep.get("label") or f"EP {ep['number']}")
        hay = f"ep{ep['number']} ep {ep['number']} part {ep['number']} {ep_code} {ep['label']} {ep['season_id']} {ep['title']} {ep['summary']} {' '.join(agencies)} {outline_txt}".lower()

        ag_disp = ", ".join(agencies[:5]) + (f" +{len(agencies)-5}" if len(agencies) > 5 else "")
        green_line = f"{ep['season_short']} · {ep['scene_count']} sections" + (f" · {ag_disp}" if ag_disp else "")

        thumb_rel = str(ep.get("thumb") or "").strip()
        thumb_html = (
            f"""            <a class="gs-thumb-link" href="{esc(ep_href)}">
              <img src="{esc(rel_root)}{esc(thumb_rel)}" alt="{esc(ep['title'])}" loading="lazy" />
              <span class="gs-thumb-dur">{esc(ep['runtime'])}</span>
            </a>"""
            if thumb_rel
            else f'<a class="gs-thumb-link" href="{esc(ep_href)}"><span class="gs-thumb-dur">{esc(ep["runtime"])}</span></a>'
        )

        yt_id = str(ep.get("youtube_id") or "").strip()
        pub_date = str(ep.get("published_date") or "").strip()
        publish_at = str(ep.get("publish_at") or "").strip()
        is_sched = is_scheduled_future(publish_at)
        ist_lbl = format_ist_label(publish_at)
        status_badge = str(ep.get("status_badge") or "").strip()

        if yt_id and not is_sched:
            yt_action = f'\n              <a class="action-watch" href="https://www.youtube.com/watch?v={esc(yt_id)}" target="_blank" rel="noopener noreferrer">▶ Watch on YouTube ↗</a>'
            foot_pill_html = f'<span class="gs-season-pill">{esc(ep["label"] + " · Published " + pub_date if pub_date else ep["label"] + " · " + ep["group"])}</span>'
        elif is_sched and yt_id:
            yt_action = f'\n              <span class="action-scheduled" data-yt-scheduled data-yt-id="{esc(yt_id)}" data-publish-at="{esc(publish_at)}">Premieres {esc(ist_lbl)}</span>'
            foot_pill_html = f'<span class="gs-season-pill" data-yt-foot-pill data-label="{esc(ep["label"])}" data-pub-date="{esc(pub_date)}" data-publish-at="{esc(publish_at)}">{esc(ep["label"])} · Scheduled {esc(pub_date)}</span>'
        elif is_sched:
            yt_action = f'\n              <span class="action-scheduled">Upcoming · {esc(ist_lbl)}</span>'
            foot_pill_html = f'<span class="gs-season-pill">{esc(ep["label"])} · Upcoming {esc(ist_lbl)}</span>'
        elif status_badge:
            yt_action = f'\n              <span class="action-scheduled">{esc(status_badge)}</span>'
            foot_pill_html = f'<span class="gs-season-pill">{esc(ep["label"])} · {esc(ep["group"])}</span>'
        else:
            yt_action = ""
            foot_pill_html = f'<span class="gs-season-pill">{esc(ep["label"])} · {esc(ep["group"])}</span>'

        credits_link = (
            f'\n              <a href="{esc(ep_href)}#ep-credits">Media credits ({len(ep.get("credits") or [])})</a>'
            if ep.get("credits")
            else ""
        )

        entries_html.append(
            f"""        <article class="gs-entry" data-ep-entry data-season="{esc(ep['season_id'])}" data-agencies="{esc(ag_pipe)}" data-haystack="{esc(hay)}">
          <div class="gs-entry-main">
{thumb_html}
            <div class="gs-entry-text">
              <h3 class="gs-title-row">
                <span class="gs-ep-tag">{esc(ep_code)}</span><a href="{esc(ep_href)}">{esc(ep['title'])}</a>
              </h3>
              <div class="gs-green-meta">{esc(green_line)}</div>
              <p class="gs-snippet">{esc(ep['summary'])}</p>
            </div>
          </div>
          <div class="gs-entry-foot">
            <div class="gs-actions">
              <a href="{esc(ep_href)}">Full dossier</a>{yt_action}
              <a href="{esc(ep_href)}#ep-sources">Sources &amp; citations ({len(ep.get('sources') or []) + len(ep.get('references') or [])})</a>{credits_link}
              <a href="{esc(ep_href)}#ep-outline">Outline ({len(ep.get('outline') or [])})</a>
              <a class="action-alert" href="{esc(ep_href)}#ep-complaints">Report error</a>
            </div>
            {foot_pill_html}
          </div>
        </article>"""
        )

    # Build 1-click topic/era quick filter chips when series has multiple groups
    qf_counts: Counter = Counter(str(e.get("season_id") or "") for e in episodes)
    qf_names: Dict[str, str] = {}
    for e in episodes:
        sid = str(e.get("season_id") or "")
        qf_names.setdefault(sid, str(e.get("season_short") or e.get("group") or sid))
    ordered_sids = [sid for sid in series_cfg["season_order"] if sid in qf_counts] + [
        sid for sid in qf_counts if sid not in series_cfg["season_order"]
    ]
    quick_filter_bar = ""
    if len(ordered_sids) > 1 and len(episodes) > len(ordered_sids):
        qf_btns = [f'<button type="button" class="qf-chip is-active" data-filter-season="ALL">All <b>({len(episodes)})</b></button>']
        for sid in ordered_sids:
            qf_btns.append(
                f'<button type="button" class="qf-chip" data-filter-season="{esc(sid)}" data-topic-name="{esc(qf_names[sid])}">{esc(qf_names[sid])} <b>({qf_counts[sid]})</b></button>'
            )
        quick_filter_bar = (
            f'        <div class="series-quick-filters" aria-label="Quick topic filters">\n'
            f'          <span class="qf-label">Jump:</span>\n          ' + "\n          ".join(qf_btns) + "\n        </div>\n"
        )

    series_pl_btn = (
        '<a class="portal-yt-btn" href="https://www.youtube.com/playlist?list=PLYdaXmy69OxA" target="_blank" rel="noopener noreferrer">▶ Full YouTube Playlist ↗</a>'
        if series_cfg["key"] == "main"
        else ""
    )

    main_html = f"""      <div class="card-wrap is-series-{esc(series_cfg['key'])}">
        <div class="dossier-nav-bar">
          <div class="gs-breadcrumb"><a href="{esc(rel_root)}index.html">Home (All 3 Series)</a> <span>/</span> <strong>{esc(series_cfg['name'])}</strong></div>
          <div>{render_series_nav_pills(rel_root, active_series=series_cfg['key'], counts=series_counts)}</div>
        </div>
        <div class="dossier-head-grid no-thumb">
          <div>
            <div class="dossier-title-row">
              <h1>{esc(series_cfg['name'])}</h1>
              {series_pl_btn}
            </div>
            <div class="gs-green-meta">{len(episodes)} episodes · {tot_src} linked portals · {tot_refs} archived citations{f" · {tot_cr} media attributions" if tot_cr else ""}</div>
            <p class="dossier-summary">{esc(series_cfg['subtitle'])}</p>
          </div>
        </div>
      </div>

{render_complaints_strip(site, rel_root, subject=f"{series_cfg['name']} Inquiry")}

      <section id="tab-episodes" class="gs-panel is-active" role="tabpanel" data-tab-panel>
{quick_filter_bar}        <div class="active-filter-bar" data-active-filter>
          <span data-active-filter-text></span>
          <button type="button" class="clear-filter-btn" data-reset-filters>Reset filters</button>
        </div>

        <div class="gs-feed">
{chr(10).join(entries_html)}
        </div>

        <nav class="gs-pagination" data-gs-pagination aria-label="Episode pages">
          <div class="gs-page-btns" data-gs-page-btns></div>
          <span class="gs-page-info" data-gs-page-info></span>
        </nav>

        <div class="empty-state" data-empty-state>
          No episodes match the current search or filter. <button type="button" class="clear-filter-btn" data-reset-filters>Show all {len(episodes)} episodes</button>
        </div>
      </section>

      <section id="tab-sources" class="gs-panel" role="tabpanel" data-tab-panel>
{render_sources_tables(sources)}
      </section>

      <section id="tab-standards" class="gs-panel" role="tabpanel" data-tab-panel>
{render_standards_blocks(site)}
      </section>

      <section id="tab-complaints" class="gs-panel" role="tabpanel" data-tab-panel>
{render_complaints_full_desk(site, ep_title=series_cfg['name'])}
        <div class="card-wrap">
          <div class="card-head"><h2>Public Corrections Log</h2><span>0 logged</span></div>
          <div class="card-body">
            <p style="margin:0;color:var(--ink-2);">No factual corrections have been required to date. Any confirmed update or institutional Right of Reply will be dated and listed here with its episode link.</p>
          </div>
        </div>
      </section>"""

    return render_shell(
        site,
        episodes,
        sources,
        series_cfg,
        series_counts,
        title=series_cfg["name"],
        description=series_cfg["subtitle"],
        canonical_path="/" + series_cfg["index_rel"],
        rel_root=rel_root,
        active_key=f"series:{series_cfg['key']}",
        active_season="",
        section_label=series_cfg["short_name"],
        stats_text=f"Showing {len(episodes)} of {len(episodes)} episodes · {tot_src} linked portals · {tot_refs} citations",
        tabs_html=tabs_html,
        main_html=main_html,
    )


def render_episode(
    site: Dict[str, Any],
    episodes: List[Dict[str, Any]],
    sources: List[Dict[str, Any]],
    ep: Dict[str, Any],
    series_cfg: Dict[str, Any],
    series_counts: Dict[str, int],
    *,
    rel_root: str,
) -> str:
    ep_sources = ep.get("sources") or []
    ep_refs = ep.get("references") or []
    ep_credits = ep.get("credits") or []
    outline = ep.get("outline") or []
    how_list = ep.get("how_to_read") or []
    corrections = ep.get("corrections") or []
    yt_id = str(ep.get("youtube_id") or "").strip()
    pub_date = str(ep.get("published_date") or "").strip()
    thumb_rel = str(ep.get("thumb") or "").strip()

    tabs_html = f"""        <div class="gs-tabs" role="tablist" data-tab-group="ep">
          <button type="button" class="gs-tab is-active" role="tab" aria-selected="true" data-tab-target="tab-all">All Sections</button>
          <button type="button" class="gs-tab" role="tab" aria-selected="false" data-tab-target="ep-sources">Sources &amp; Reading <span class="gs-tab-cnt">({len(ep_sources) + len(ep_refs)})</span></button>
          <button type="button" class="gs-tab" role="tab" aria-selected="false" data-tab-target="ep-outline">Outline <span class="gs-tab-cnt">({len(outline)})</span></button>
          <button type="button" class="gs-tab" role="tab" aria-selected="false" data-tab-target="ep-credits">Credits <span class="gs-tab-cnt">({len(ep_credits)})</span></button>
          <button type="button" class="gs-tab is-alert" role="tab" aria-selected="false" data-tab-target="ep-complaints">Complaints <span class="gs-tab-cnt">({len(corrections)})</span></button>
        </div>"""

    publish_at = str(ep.get("publish_at") or "").strip()
    is_sched = is_scheduled_future(publish_at)
    ist_lbl = format_ist_label(publish_at)
    chan_url = str(site.get("youtube_channel_url") or "https://www.youtube.com").strip()
    has_video_stage = bool((yt_id and not is_sched) or is_sched)
    video_stage_html = ""
    video_card_attrs = ""
    watch_chip_html = ""

    if yt_id and not is_sched:
        yt_watch_url = f"https://www.youtube.com/watch?v={esc(yt_id)}"
        video_stage_html = f"""          <div class="video-wrap">
            <iframe src="https://www.youtube-nocookie.com/embed/{esc(yt_id)}" title="{esc(ep['title'])}" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" allowfullscreen></iframe>
          </div>"""
        watch_chip_html = f'<a class="dq-chip is-watch" href="{yt_watch_url}" target="_blank" rel="noopener noreferrer">▶ Watch on YouTube ↗</a>'
    elif is_sched:
        bg_img = f'<img src="{esc(rel_root)}{esc(thumb_rel)}" alt="" loading="lazy" />' if thumb_rel else ""
        if yt_id:
            video_card_attrs = (
                f' data-yt-video-card data-yt-id="{esc(yt_id)}" data-yt-title="{esc(ep["title"])}" '
                f'data-publish-at="{esc(publish_at)}" data-pub-date="{esc(pub_date)}"'
            )
        video_stage_html = f"""          <div class="video-wrap">
            <div class="video-scheduled-stage">
              {bg_img}
              <div class="video-scheduled-inner">
                <div class="video-scheduled-kicker">Scheduled Release on YouTube</div>
                <div class="video-scheduled-time">Premieres {esc(ist_lbl)}</div>
                <a class="video-scheduled-btn" href="{esc(chan_url)}" target="_blank" rel="noopener noreferrer">Subscribe on YouTube ↗</a>
              </div>
            </div>
          </div>"""
        watch_chip_html = f'<a class="dq-chip watch-ext-link" href="{esc(chan_url)}" target="_blank" rel="noopener noreferrer">Scheduled: {esc(ist_lbl)}</a>'

    src_rows = "\n".join(
        f"""            <tr>
              <td style="width:26%;"><strong>{esc(s['agency'])}</strong></td>
              <td><a href="{esc(s['url'])}" target="_blank" rel="noopener noreferrer">{esc(s['title'])} ↗</a></td>
            </tr>"""
        for s in ep_sources
    )

    ref_rows = []
    for r in ep_refs:
        r_title = esc(r.get("title") or "")
        r_url = str(r.get("url") or "").strip()
        t_cell = f'<a href="{esc(r_url)}" target="_blank" rel="noopener noreferrer"><strong>{r_title}</strong> ↗</a>' if r_url else f"<strong>{r_title}</strong>"
        meta_parts = [x for x in (r.get("author"), r.get("year")) if x]
        meta_line = f'<div style="font-size:12px;color:var(--muted);margin-top:2px;">{esc(" · ".join(meta_parts))}</div>' if meta_parts else ""
        note_line = f'<div style="font-size:12.5px;color:var(--ink-2);margin-top:4px;">{esc(r.get("note") or "")}</div>' if r.get("note") else ""
        ref_rows.append(
            f"""            <tr>
              <td style="width:18%;"><span class="lic-pill">{esc(r.get('category') or 'Reference')}</span></td>
              <td>{t_cell}{meta_line}{note_line}</td>
            </tr>"""
        )
    refs_card_html = (
        f"""        <div class="card-wrap">
          <div class="card-head"><h2>Books, Studies &amp; Primary Citations</h2><span>{len(ep_refs)} archived works</span></div>
          <table class="gs-table">
            <thead><tr><th>Type</th><th>Work, Author &amp; Key Finding</th></tr></thead>
            <tbody>
{chr(10).join(ref_rows)}
            </tbody>
          </table>
        </div>"""
        if ep_refs
        else ""
    )

    out_rows = "\n".join(
        f"""            <tr>
              <td style="width:10%;color:var(--muted);font-variant-numeric:tabular-nums;">{esc(o['time'])}</td>
              <td>{esc(o['headline'])}</td>
              <td style="width:24%;text-align:right;">{f'<span class="stat-badge">{esc(o["stat"])}</span>' if o.get("stat") else ''}</td>
            </tr>"""
        for o in outline
    )

    cr_rows = []
    for c in ep_credits:
        lic = esc(c.get("license") or "")
        lic_url = str(c.get("license_url") or "").strip()
        lic_html = (
            f'<a class="lic-pill" href="{esc(lic_url)}" target="_blank" rel="noopener noreferrer">{lic}</a>'
            if lic_url
            else f'<span class="lic-pill">{lic}</span>'
        )
        src_url = str(c.get("source_url") or "").strip()
        t_html = (
            f'<a href="{esc(src_url)}" target="_blank" rel="noopener noreferrer">{esc(c["title"])} ↗</a>'
            if src_url
            else esc(c["title"])
        )
        cr_rows.append(
            f"""            <tr>
              <td>{t_html}</td>
              <td style="width:28%;">{esc(c.get('author') or '')}</td>
              <td style="width:18%;">{lic_html}</td>
            </tr>"""
        )

    how_lis = "\n".join(f"          <li>{esc(x)}</li>" for x in how_list)
    corr_html = (
        '<ul class="gs-list">' + "".join(
            f"<li><strong>{esc(c.get('date',''))}:</strong> {esc(c.get('note',''))}</li>" for c in corrections
        ) + "</ul>"
        if corrections
        else f'<p style="margin:0;color:var(--ink-2);">No corrections logged for this episode to date. Report any error or attribution issue to <a href="mailto:{esc(site["contact_email"])}">{esc(site["contact_email"])}</a>.</p>'
    )

    ep_code = str(ep.get("ep_code") or ep.get("label") or f"EP {ep['number']}")
    ep_idx = next((i for i, e in enumerate(episodes) if e["id"] == ep["id"]), 0)
    prev_ep = episodes[ep_idx - 1] if ep_idx > 0 else None
    next_ep = episodes[ep_idx + 1] if ep_idx + 1 < len(episodes) else None
    prev_code = str(prev_ep.get("ep_code") or prev_ep.get("label") or f"EP {prev_ep['number']}") if prev_ep else ""
    next_code = str(next_ep.get("ep_code") or next_ep.get("label") or f"EP {next_ep['number']}") if next_ep else ""
    prev_a = f'<a href="./{prev_ep["id"]}.html" data-prev-ep title="Previous episode ([)">← {esc(prev_code)}</a>' if prev_ep else ""
    next_a = f'<a href="./{next_ep["id"]}.html" data-next-ep title="Next episode (])">{esc(next_code)} →</a>' if next_ep else ""
    series_home_href = f"{rel_root}{series_cfg['index_rel']}"

    ep_jump_btns = []
    if prev_ep:
        ep_jump_btns.append(f'<a class="ep-jump-btn" href="./{prev_ep["id"]}.html" title="{esc(prev_code)}: {esc(prev_ep["title"])} ([)">← {esc(prev_code)}</a>')
    if next_ep:
        ep_jump_btns.append(f'<a class="ep-jump-btn" href="./{next_ep["id"]}.html" title="{esc(next_code)}: {esc(next_ep["title"])} (])">{esc(next_code)} →</a>')
    ep_jump_html = f'<div class="ep-jump-nav" aria-label="Adjacent episodes">{"".join(ep_jump_btns)}</div>' if ep_jump_btns else ""

    quick_bar_html = f"""            <div class="dossier-quick-bar">
              {watch_chip_html}
              <a class="dq-chip" href="#ep-sources" data-open-tab="ep-sources">Sources ({len(ep_sources) + len(ep_refs)})</a>
              <a class="dq-chip" href="#ep-outline" data-open-tab="ep-outline">Outline ({len(outline)})</a>
              <a class="dq-chip" href="#ep-credits" data-open-tab="ep-credits">Credits ({len(ep_credits)})</a>
              <a class="dq-chip is-alert" href="#ep-complaints" data-open-tab="ep-complaints">Report Error</a>
            </div>"""

    pub_meta_tail = f" · Published {pub_date}" if (pub_date and not is_sched) else (f" · Premieres {ist_lbl}" if is_sched else "")
    green_meta_line = f"{ep['group']} · {ep['runtime']} · {ep['scene_count']} sections · {len(ep_sources)} portals · {len(ep_refs)} citations · {len(ep_credits)} credits{pub_meta_tail}"

    if has_video_stage:
        hero_inner_html = f"""        <div class="dossier-hero-split"{video_card_attrs}>
          <div class="dossier-hero-media">
{video_stage_html}
          </div>
          <div class="dossier-hero-info">
            <h1><span class="gs-ep-tag">{esc(ep_code)}</span>{esc(ep['title'])}</h1>
            <div class="gs-green-meta">{esc(green_meta_line)}</div>
            <p class="dossier-summary">{esc(ep['summary'])}</p>
{quick_bar_html}
          </div>
        </div>"""
    else:
        thumb_box = (
            f"""          <div class="gs-thumb-link" style="cursor:default;">
            <img src="{esc(rel_root)}{esc(thumb_rel)}" alt="{esc(ep['title'])}" />
            <span class="gs-thumb-dur">{esc(ep['runtime'])}</span>
          </div>"""
            if thumb_rel
            else ""
        )
        hero_inner_html = f"""        <div class="dossier-head-grid {'' if thumb_rel else 'no-thumb'}">
{thumb_box}
          <div>
            <h1><span class="gs-ep-tag">{esc(ep_code)}</span>{esc(ep['title'])}</h1>
            <div class="gs-green-meta">{esc(green_meta_line)}</div>
            <p class="dossier-summary">{esc(ep['summary'])}</p>
{quick_bar_html}
          </div>
        </div>"""

    credits_body = (
        f"""          <table class="gs-table">
            <thead><tr><th>Work</th><th>Author / Archive</th><th>License</th></tr></thead>
            <tbody>
{chr(10).join(cr_rows)}
            </tbody>
          </table>"""
        if cr_rows
        else f'          <div class="card-body"><p style="margin:0;color:var(--ink-2);">Full per-frame Wikimedia Commons and archival attribution ledger will publish alongside the final YouTube master release.</p></div>'
    )

    how_fold_html = (
        f"""          <details class="compact-fold">
            <summary><span class="cf-left">How to Read the Numbers &amp; Methodology</span><span class="cf-meta">{len(how_list)} notes</span></summary>
            <div class="compact-fold-body">
              <ul class="gs-list">
{how_lis}
              </ul>
            </div>
          </details>"""
        if how_list
        else ""
    )

    prev_bottom = f'<a href="./{prev_ep["id"]}.html">← {esc(prev_code)}: {esc(prev_ep["title"][:42])}</a>' if prev_ep else f'<a href="{esc(series_home_href)}">← {esc(series_cfg["short_name"])}</a>'
    next_bottom = f'<a href="./{next_ep["id"]}.html">{esc(next_code)}: {esc(next_ep["title"][:42])} →</a>' if next_ep else f'<a href="{esc(series_home_href)}">{esc(series_cfg["short_name"])} Index →</a>'

    main_html = f"""      <div class="card-wrap is-series-{esc(series_cfg['key'])}">
        <div class="dossier-nav-bar">
          <div class="gs-breadcrumb">
            <a href="{esc(rel_root)}index.html">Home</a> <span>/</span>
            <a href="{esc(series_home_href)}">{esc(series_cfg['short_name'])}</a>
            {f'<span>·</span> {prev_a}' if prev_a else ''}
          </div>
          <div>{next_a}</div>
        </div>
{hero_inner_html}
      </div>

{render_complaints_strip(site, rel_root, subject=f"{series_cfg['short_name']} {ep_code}: {ep['title']}")}

      <section id="ep-sources" class="gs-panel is-active" role="tabpanel" data-tab-panel>
        <div class="card-wrap">
          <div class="card-head"><h2>Primary Sources &amp; Official Records</h2><span>{len(ep_sources)} cited portals</span></div>
          <table class="gs-table">
            <thead><tr><th>Agency / Body</th><th>Official Record / Repository</th></tr></thead>
            <tbody>
{src_rows}
            </tbody>
          </table>
{how_fold_html}
        </div>
{refs_card_html}
      </section>

      <section id="ep-outline" class="gs-panel is-active" role="tabpanel" data-tab-panel>
        <div class="card-wrap">
          <div class="card-head"><h2>Episode Chapter &amp; Evidence Outline</h2><span>{len(outline)} indexed points</span></div>
          <table class="gs-table">
            <thead><tr><th>Time</th><th>Section / Key Claim</th><th style="text-align:right;">Key Figure</th></tr></thead>
            <tbody>
{out_rows}
            </tbody>
          </table>
        </div>
      </section>

      <section id="ep-credits" class="gs-panel is-active" role="tabpanel" data-tab-panel>
        <div class="card-wrap">
          <div class="card-head"><h2>Third-Party Media &amp; Cartography Attributions</h2><span>{len(ep_credits)} verified works</span></div>
{credits_body}
          <div class="card-body" style="background:var(--card-tint);border-top:1px solid var(--border-soft);">
            <p style="font-size:11.4px;color:var(--muted);margin:0;">{esc(ep.get('original_media_note') or '')}</p>
          </div>
        </div>
      </section>

      <section id="ep-complaints" class="gs-panel is-active" role="tabpanel" data-tab-panel>
{render_complaints_full_desk(site, ep_title=f"{series_cfg['short_name']} {ep_code}: {ep['title']}")}
        <div class="card-wrap">
          <div class="card-head"><h2>Episode Corrections Log</h2><span>{len(corrections)} logged</span></div>
          <div class="card-body">
            {corr_html}
          </div>
        </div>
      </section>

      <nav class="dossier-bottom-nav" aria-label="Episode pagination">
        <span>{prev_bottom}</span>
        <span><a href="#top">↑ Top</a> · <a href="{esc(series_home_href)}">All Episodes</a></span>
        <span>{next_bottom}</span>
      </nav>"""

    return render_shell(
        site,
        episodes,
        sources,
        series_cfg,
        series_counts,
        title=f"{ep_code}: {ep['title']} · {series_cfg['short_name']}",
        description=ep["summary"],
        canonical_path=f"/{series_cfg['ep_dir_rel']}/{ep['id']}.html",
        rel_root=rel_root,
        active_key=f"ep:{series_cfg['key']}:{ep['id']}",
        active_season=str(ep.get("season_id") or ""),
        section_label=f"{series_cfg['short_name']} · {ep_code}",
        stats_text=f"{ep['season_short']} · {ep['runtime']} · {len(ep_sources)} portals · {len(ep_refs)} citations",
        tabs_html=tabs_html,
        main_html=main_html,
        sub_extra_html=ep_jump_html,
    )


def render_sources_page(site: Dict[str, Any], series1_eps: List[Dict[str, Any]], sources: List[Dict[str, Any]], series1_cfg: Dict[str, Any], series_counts: Dict[str, int]) -> str:
    main_html = f"""{render_complaints_strip(site, "./", subject="Source Inquiry: What Actually Stops India")}
      <div class="card-wrap">
        <div class="dossier-head-grid no-thumb">
          <div>
            <h1>Official Data Portals</h1>
            <div class="gs-green-meta">{len(sources)} verified public repositories · Shared across all three documentary series</div>
            <p class="dossier-summary">Every episode across What Actually Stops India, India: The 1.5 Billion Story, and India Beyond Borders cites published official datasets, statutory filings, and public performance audits.</p>
          </div>
        </div>
      </div>
{render_sources_tables(sources)}"""

    return render_shell(
        site,
        series1_eps,
        sources,
        series1_cfg,
        series_counts,
        title="Official Data Portals",
        description="Primary Indian and international public data repositories referenced across all three documentary series.",
        canonical_path="/sources.html",
        rel_root="./",
        active_key="sources",
        active_season="",
        section_label="Data Portals",
        stats_text=f"{len(sources)} official sovereign & international portals",
        tabs_html="",
        main_html=main_html,
    )


def render_standards_page(site: Dict[str, Any], series1_eps: List[Dict[str, Any]], sources: List[Dict[str, Any]], series1_cfg: Dict[str, Any], series_counts: Dict[str, int]) -> str:
    main_html = f"""      <div class="card-wrap">
        <div class="dossier-head-grid no-thumb">
          <div>
            <h1>Editorial Standards, Complaints &amp; Privacy</h1>
            <div class="gs-green-meta">Independent documentary reference archive · {esc(site['domain'])} · Complaints: {esc(site['contact_email'])}</div>
          </div>
        </div>
      </div>

      <div id="complaints">
        <div id="corrections"></div>
{render_complaints_full_desk(site)}
      </div>

{render_standards_blocks(site)}"""

    return render_shell(
        site,
        series1_eps,
        sources,
        series1_cfg,
        series_counts,
        title="Standards, Complaints & Privacy",
        description="Editorial method, legal notice, complaints and right-of-reply email desk, media licensing, and cookieless privacy policy.",
        canonical_path="/standards.html",
        rel_root="./",
        active_key="standards",
        active_season="",
        section_label="Standards",
        stats_text=f"Complaints & Right of Reply: {site['contact_email']} · Zero cookies",
        tabs_html="",
        main_html=main_html,
    )


def render_404(site: Dict[str, Any], series1_eps: List[Dict[str, Any]], sources: List[Dict[str, Any]], series1_cfg: Dict[str, Any], series_counts: Dict[str, int]) -> str:
    main_html = """      <div class="card-wrap">
        <div class="dossier-head-grid no-thumb">
          <div>
            <h1>404: Page Not Found</h1>
            <p class="dossier-summary">The requested page does not exist on this companion index. <a href="./index.html">Return to all three documentary series →</a></p>
          </div>
        </div>
      </div>"""
    return render_shell(
        site,
        series1_eps,
        sources,
        series1_cfg,
        series_counts,
        title="Page Not Found",
        description="Page not found.",
        canonical_path="/404.html",
        rel_root="./",
        active_key="",
        active_season="",
        section_label="404",
        stats_text="Not found",
        tabs_html="",
        main_html=main_html,
    )


def verify_build_and_links() -> int:
    hygiene_violations: List[str] = []
    link_violations: List[str] = []
    checked_links = 0

    ids_by_file: Dict[pathlib.Path, Set[str]] = {}
    html_files = sorted(DIST_DIR.rglob("*.html"))
    for p in html_files:
        txt = p.read_text(encoding="utf-8", errors="ignore")
        ids_by_file[p.resolve()] = set(re.findall(r'\bid="([^"]+)"', txt))

    for p in sorted(DIST_DIR.rglob("*")):
        if not p.is_file() or p.suffix not in (".html", ".xml", ".txt"):
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        if LOCAL_HYGIENE_RE is not None:
            for m in LOCAL_HYGIENE_RE.finditer(txt):
                hygiene_violations.append(f"{p.relative_to(DIST_DIR)}: matched restricted term '{m.group(0)}'")

        if p.suffix != ".html":
            continue

        for attr, val in re.findall(r'\b(href|src)="([^"]+)"', txt):
            if val.startswith(("http://", "https://", "mailto:", "tel:")):
                continue
            checked_links += 1
            if val.startswith("#"):
                anchor = val[1:]
                if anchor not in ids_by_file[p.resolve()]:
                    link_violations.append(f"{p.relative_to(DIST_DIR)}: missing local anchor '{val}'")
                continue
            path_part, _, anchor = val.partition("#")
            path_part = path_part.split("?")[0]
            target = (DIST_DIR / path_part.lstrip("/")).resolve() if path_part.startswith("/") else (p.parent / path_part).resolve()
            if not target.is_file():
                link_violations.append(f"{p.relative_to(DIST_DIR)}: broken {attr}='{val}' (resolved {target}, is_file=False)")
            elif anchor and target in ids_by_file and anchor not in ids_by_file[target]:
                link_violations.append(f"{p.relative_to(DIST_DIR)}: missing anchor '#{anchor}' in {target.relative_to(DIST_DIR)}")

    if hygiene_violations:
        print("[HYGIENE CHECK FAIL]")
        for v in hygiene_violations[:25]:
            print("  -", v)
        raise SystemExit(2)
    if link_violations:
        print("[INTERNAL LINK GATE FAIL]")
        for v in link_violations[:25]:
            print("  -", v)
        raise SystemExit(3)
    return checked_links


def build_site() -> None:
    site = json.loads((DATA_DIR / "site.json").read_text(encoding="utf-8"))
    all_series1 = json.loads((DATA_DIR / "episodes.json").read_text(encoding="utf-8"))
    series1_eps = [e for e in all_series1 if e.get("published") is True]
    pop_p = DATA_DIR / "population_episodes.json"
    emig_p = DATA_DIR / "emigration_episodes.json"
    pop_eps = json.loads(pop_p.read_text(encoding="utf-8")) if pop_p.exists() else []
    emig_eps = json.loads(emig_p.read_text(encoding="utf-8")) if emig_p.exists() else []
    sources = json.loads((DATA_DIR / "sources.json").read_text(encoding="utf-8"))

    series_counts = {"main": len(series1_eps), "population": len(pop_eps), "emigration": len(emig_eps)}

    series1_cfg = {
        "key": "main",
        "name": "What Actually Stops India",
        "short_name": "What Actually Stops India",
        "subtitle": site["description"],
        "index_rel": "series/index.html",
        "ep_dir_rel": "episodes",
        "rail_heading": "Topics & Episodes",
        "season_order": SERIES1_SEASON_ORDER,
        "search_placeholder": f"Search {len(series1_eps)} episodes, agencies (MoRTH, NJDG, ISRO…), topics (/)",
    }
    pop_cfg = {
        "key": "population",
        "name": "India: The 1.5 Billion Story",
        "short_name": "Population Documentary",
        "subtitle": "A 7-part demographic investigation into India's falling birth rate, the 1976 Emergency sterilisations, Census 2027, 456M internal migrants, and ageing before getting rich.",
        "index_rel": "population/index.html",
        "ep_dir_rel": "population/episodes",
        "rail_heading": "Population Parts (1–7)",
        "season_order": POP_SEASON_ORDER,
        "search_placeholder": f"Search {len(pop_eps)} Population episodes (Census, NFHS, 1976, Ageing…) (/)",
    }
    emig_cfg = {
        "key": "emigration",
        "name": "India Beyond Borders: History of Indian Emigration",
        "short_name": "India Beyond Borders",
        "subtitle": "A 20-part historical and statistical documentary tracing subcontinental mobility from Indo-Roman monsoon ports and indenture to the Gulf, 1965 America, Brexit/COVID rate shocks, belonging flashpoints, and 2050.",
        "index_rel": "emigration/index.html",
        "ep_dir_rel": "emigration/episodes",
        "rail_heading": "Emigration Eras & Parts (1–20)",
        "season_order": EMIG_SEASON_ORDER,
        "search_placeholder": f"Search {len(emig_eps)} Emigration episodes (Girmitiya, Gulf, H-1B, 2050…) (/)",
    }

    if DIST_DIR.exists():
        shutil.rmtree(DIST_DIR)
    DIST_DIR.mkdir(parents=True)
    shutil.copytree(ASSETS_DIR, DIST_DIR / "assets")

    sitemap_urls = ["/"]

    # 1. Portal Home (3 Clickable Series Blocks)
    (DIST_DIR / "index.html").write_text(
        render_portal_home(site, series1_eps, pop_eps, emig_eps, sources, series1_cfg, series_counts),
        encoding="utf-8",
    )

    # 2. Series 1: What Actually Stops India (/series/index.html + existing /episodes/epXX.html URLs preserved!)
    (DIST_DIR / "series").mkdir(parents=True, exist_ok=True)
    (DIST_DIR / "series" / "index.html").write_text(
        render_series_index(site, series1_eps, sources, series1_cfg, series_counts),
        encoding="utf-8",
    )
    sitemap_urls.append("/series/index.html")
    series1_ep_dir = DIST_DIR / "episodes"
    series1_ep_dir.mkdir(parents=True, exist_ok=True)
    for ep in series1_eps:
        (series1_ep_dir / f"{ep['id']}.html").write_text(
            render_episode(site, series1_eps, sources, ep, series1_cfg, series_counts, rel_root="../"),
            encoding="utf-8",
        )
        sitemap_urls.append(f"/episodes/{ep['id']}.html")

    # 3. Series 2: Population Documentary (/population/index.html + /population/episodes/epXX.html)
    (DIST_DIR / "population" / "episodes").mkdir(parents=True, exist_ok=True)
    (DIST_DIR / "population" / "index.html").write_text(
        render_series_index(site, pop_eps, sources, pop_cfg, series_counts),
        encoding="utf-8",
    )
    sitemap_urls.append("/population/index.html")
    for ep in pop_eps:
        (DIST_DIR / "population" / "episodes" / f"{ep['id']}.html").write_text(
            render_episode(site, pop_eps, sources, ep, pop_cfg, series_counts, rel_root="../../"),
            encoding="utf-8",
        )
        sitemap_urls.append(f"/population/episodes/{ep['id']}.html")

    # 4. Series 3: Emigration Documentary (/emigration/index.html + /emigration/episodes/epXX.html)
    (DIST_DIR / "emigration" / "episodes").mkdir(parents=True, exist_ok=True)
    (DIST_DIR / "emigration" / "index.html").write_text(
        render_series_index(site, emig_eps, sources, emig_cfg, series_counts),
        encoding="utf-8",
    )
    sitemap_urls.append("/emigration/index.html")
    for ep in emig_eps:
        (DIST_DIR / "emigration" / "episodes" / f"{ep['id']}.html").write_text(
            render_episode(site, emig_eps, sources, ep, emig_cfg, series_counts, rel_root="../../"),
            encoding="utf-8",
        )
        sitemap_urls.append(f"/emigration/episodes/{ep['id']}.html")

    # 5. Shared Portals, Standards & 404
    (DIST_DIR / "sources.html").write_text(render_sources_page(site, series1_eps, sources, series1_cfg, series_counts), encoding="utf-8")
    sitemap_urls.append("/sources.html")
    (DIST_DIR / "standards.html").write_text(render_standards_page(site, series1_eps, sources, series1_cfg, series_counts), encoding="utf-8")
    sitemap_urls.append("/standards.html")
    (DIST_DIR / "404.html").write_text(render_404(site, series1_eps, sources, series1_cfg, series_counts), encoding="utf-8")

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    base = site["base_url"].rstrip("/")
    sm_entries = "\n".join(
        f"  <url><loc>{esc(base + u)}</loc><lastmod>{today}</lastmod></url>" for u in sitemap_urls
    )
    (DIST_DIR / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{sm_entries}\n</urlset>\n',
        encoding="utf-8",
    )
    (DIST_DIR / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\n\nSitemap: {base}/sitemap.xml\n",
        encoding="utf-8",
    )
    (DIST_DIR / "CNAME").write_text(f"{site['domain']}\n", encoding="utf-8")
    (DIST_DIR / ".nojekyll").write_text("", encoding="utf-8")
    (DIST_DIR / "_headers").write_text(
        """/*
  X-Frame-Options: DENY
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=(), interest-cohort=()
  Strict-Transport-Security: max-age=31536000; includeSubDomains; preload
""",
        encoding="utf-8",
    )
    (DIST_DIR / "_redirects").write_text(
        """/series /series/index.html 200
/population /population/index.html 200
/emigration /emigration/index.html 200
/sources /sources.html 200
/sources/ /sources.html 301
/standards /standards.html 200
/standards/ /standards.html 301
/complaints /standards.html#complaints 301
/complaints/ /standards.html#complaints 301
/corrections /standards.html#corrections 301
/corrections/ /standards.html#corrections 301
/methodology/corrections/ /standards.html#corrections 301
/privacy /standards.html#privacy 301
/privacy/ /standards.html#privacy 301
""",
        encoding="utf-8",
    )

    checked_links = verify_build_and_links()
    total_kb = sum(p.stat().st_size for p in DIST_DIR.rglob("*") if p.is_file()) / 1024.0
    print(
        f"[BUILD PASS] {len(sitemap_urls)} pages built into {DIST_DIR} ({total_kb/1024.0:.2f} MiB | "
        f"Series1={len(series1_eps)}, Population={len(pop_eps)}, Emigration={len(emig_eps)}) "
        f"| Internal links & images verified: {checked_links}/{checked_links} | Hygiene check: 0 violations"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="Build whatactuallystopsindia.com static site")
    ap.parse_args()
    build_site()


if __name__ == "__main__":
    main()
