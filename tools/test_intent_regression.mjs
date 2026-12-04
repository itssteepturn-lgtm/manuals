#!/usr/bin/env node
/**
 * Regression: merged-intent keep-or-skip
 * Rule: lexicon hit = keep; no hit = skip; then cards can be ranked from that intent.
 */
import fs from 'fs';
import path from 'path';
import vm from 'vm';
import { fileURLToPath } from 'url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const html = fs.readFileSync(path.join(root, 'index.html'), 'utf8');
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
/* First big script holds lexicon/intent helpers (before DOM $ boot). */
const intentSrc = scripts.find((s) => s.includes('function prepareIntent') && s.includes('function extractLexHits'));
if (!intentSrc) {
  console.error('FAIL: could not locate intent script block in index.html');
  process.exit(1);
}

const lexicon = JSON.parse(fs.readFileSync(path.join(root, 'lexicon.json'), 'utf8'));
const manuals = {};
for (const name of ['A330-FCOM', 'A330-FCTM', 'A330-QRH', 'A330-MEL', 'A330-SOP']) {
  const j = JSON.parse(fs.readFileSync(path.join(root, `${name}.manual.json`), 'utf8'));
  manuals[name] = j.chunks || [];
}

const sandbox = {
  console,
  Map,
  Set,
  Array,
  Math,
  JSON,
  Date,
  RegExp,
  String,
  Object,
  Intl,
  LEX: null,
  LEX_STORE: null,
  FZ: null,
  SI: null,
  HOMO: null,
};
vm.createContext(sandbox);
vm.runInContext(intentSrc, sandbox, { filename: 'index.html#intent' });

const store = {
  v: lexicon.v || 2,
  df: lexicon.df || {},
  titled: lexicon.titled || {},
  sources: lexicon.sources || {},
  termCount: lexicon.termCount || 0,
};
sandbox.LEX_STORE = store;
sandbox.materializeLex(store);

const DB = [];
for (const [name, chunks] of Object.entries(manuals)) {
  for (const c of chunks) {
    const copy = { ...c, m: name };
    sandbox.prepChunk(copy, name);
    DB.push(copy);
  }
}

function assert(cond, msg) {
  if (!cond) throw new Error(msg);
}

const cases = [
  {
    name: '指示空速不可靠记忆项目',
    q: '指示空速不可靠记忆项目',
    /* synonym OR groups: at least one compound from the airspeed family */
    mustKeepAnyOf: ['指示空速不可靠', '空速不可靠', '不可靠空速', '空速指示不可靠'],
    mustKeep: ['记忆项目'],
    mustNotBeOnly: ['指示', '项目'],
  },
  {
    name: '空速不可靠',
    q: '空速不可靠',
    mustKeepAnyOf: ['空速不可靠', '不可靠空速', '空速指示不可靠'],
  },
  {
    name: '不可靠空速记忆项目',
    q: '不可靠空速记忆项目',
    mustKeepAnyOf: ['不可靠空速', '空速不可靠', '指示空速不可靠'],
    mustKeep: ['记忆项目'],
  },
  {
    name: '机头高改出',
    q: '机头高改出逻辑',
    mustKeep: ['机头高', '改出逻辑'],
  },
  {
    name: '绿液压系统',
    q: '绿液压系统失效怎么办',
    mustKeepAnyOf: ['绿液压系统', '绿液压', '绿系统'],
  },
  {
    name: '最大着陆重量',
    q: '330最大着陆重量',
    mustKeepAnyOf: ['最大着陆重量', '着陆重量'],
  },
  {
    name: '紧急下降',
    q: '座舱紧急下降记忆项目',
    mustKeep: ['紧急下降', '记忆项目'],
  },
  {
    name: 'noise-only skipped',
    q: '嗯那个然后怎么样',
    expectEmptyOrNoAviation: true,
  },
];

let failed = 0;
const results = [];

for (const tc of cases) {
  try {
    const typed = sandbox.prepareQuery(DB, tc.q, [], []);
    const voice = sandbox.prepareIntent(DB, [tc.q], [], []);
    const tags = sandbox.keyTerms(typed.q, new Set(), new Map(), typed.lexFixes, typed.hitTerms);
    const tagStr = tags.map((t) => t.t);
    const hits = typed.hitTerms || [];
    const vhits = voice.hitTerms || [];

    if (tc.expectEmptyOrNoAviation) {
      assert(
        hits.length === 0 || hits.every((h) => !/空速|液压|着陆|记忆|机头|紧急/.test(h)),
        `noise should not keep aviation compounds, got ${hits}`
      );
    }
    if (tc.mustKeep) {
      for (const k of tc.mustKeep) {
        assert(hits.includes(k) || vhits.includes(k), `missing keep ${k}; typed=${hits} voice=${vhits}`);
      }
    }
    if (tc.mustKeepAnyOf) {
      assert(
        tc.mustKeepAnyOf.some((k) => hits.includes(k) || vhits.includes(k)),
        `expected one of ${tc.mustKeepAnyOf}; typedHits=${hits} voiceHits=${vhits}`
      );
    }
    if (tc.mustNotBeOnly) {
      const onlyWeak =
        tagStr.length > 0 &&
        tagStr.every((t) => tc.mustNotBeOnly.includes(t)) &&
        !hits.some((h) => h.length >= 4);
      assert(!onlyWeak, `tags collapsed to weak-only ${tagStr}; hits=${hits}`);
    }

    /* search should prefer cards that cover intent compounds when present */
    const P = typed;
    const r = sandbox.searchDB(DB, P);
    const top = (r.hits || []).slice(0, 5).map((h) => ({
      id: h.c.id,
      ld: (h.c.ld || '').slice(0, 48),
      s: +h.s.toFixed(3),
    }));

    results.push({ name: tc.name, ok: true, hits, tags: tagStr, top });
    console.log(`PASS  ${tc.name}`);
    console.log(`      hits=${JSON.stringify(hits)} tags=${JSON.stringify(tagStr)}`);
    if (top[0]) console.log(`      top=${top[0].id} ${top[0].ld}`);
  } catch (e) {
    failed++;
    results.push({ name: tc.name, ok: false, error: String(e.message || e) });
    console.error(`FAIL  ${tc.name}: ${e.message || e}`);
  }
}

/* Card gap note for the motivating query */
const asi = DB.filter(
  (c) =>
    /空速不可靠|指示空速不可靠|UNRELIABLE|记忆项目/.test(
      `${c.ld || ''} ${c.t || ''} ${c.tags || ''} ${c.id || ''}`
    )
);
console.log('\nCard coverage for 空速/记忆:');
if (!asi.length) {
  console.log('  NOTE: no KP card currently titles/aliases 指示空速不可靠 / memory items in converted packs.');
} else {
  asi.slice(0, 8).forEach((c) => console.log(`  ${c.m} ${c.id} | ${(c.ld || '').slice(0, 60)}`));
}

console.log(`\n${cases.length - failed}/${cases.length} passed`);
process.exit(failed ? 1 : 0);
