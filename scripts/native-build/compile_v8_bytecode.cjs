#!/usr/bin/env node
/**
 * Closed-Source V8 Eager Bytecode Compiler & AES-256-GCM Sealer for NidoAI SEA.
 *
 * Compiles minified CJS bundles (`gateway.cjs`, `agent.cjs`) into eager V8 Ignition
 * bytecode (`--no-lazy --no-flush-bytecode`), compresses with deflate level 9, seals
 * each artifact with a per-build random AES-256-GCM key, discards all JS source, and
 * emits a minimal SEA loader (`sea-loader.cjs`) that executes directly from binary V8
 * bytecode via `node:sea` assets with ZERO plaintext JS shipped in the binary.
 */
'use strict';

const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const v8 = require('node:v8');
const vm = require('node:vm');
const zlib = require('node:zlib');

v8.setFlagsFromString('--no-lazy');
v8.setFlagsFromString('--no-flush-bytecode');

function usage() {
  console.error(
    'Usage: compile_v8_bytecode.cjs --gateway <gateway.cjs> --agent <agent.cjs> --out-dir <dir>'
  );
  process.exit(2);
}

const args = process.argv.slice(2);
let gatewayIn = '';
let agentIn = '';
let outDir = '';
for (let i = 0; i < args.length; i += 1) {
  if (args[i] === '--gateway') gatewayIn = args[++i] || '';
  else if (args[i] === '--agent') agentIn = args[++i] || '';
  else if (args[i] === '--out-dir') outDir = args[++i] || '';
  else usage();
}
if (!gatewayIn || !agentIn || !outDir) usage();

fs.mkdirSync(outDir, { recursive: true });

// Per-build random 256-bit key split across two XOR masks inside the minimal loader
const key = crypto.randomBytes(32);
const maskA = crypto.randomBytes(32);
const maskB = Buffer.alloc(32);
for (let i = 0; i < 32; i += 1) {
  maskB[i] = key[i] ^ maskA[i];
}

function sealBundle(label, inputPath, outputPath) {
  const rawJs = fs.readFileSync(inputPath, 'utf8').replace(/^#![^\r\n]*\r?\n/, '');
  const wrapped = `(function(exports,require,module,__filename,__dirname){${rawJs}\n})`;
  const script = new vm.Script(wrapped, {
    filename: `nido://${label}`,
    produceCachedData: true,
  });
  const jsc = script.createCachedData();
  if (!jsc || jsc.length < 64) {
    throw new Error(`Failed to produce V8 cached bytecode for ${label}`);
  }

  // Self-verify zero-source execution compilation before sealing
  const probe = new vm.Script(' '.repeat(wrapped.length), {
    cachedData: jsc,
    filename: `nido://${label}`,
  });
  if (probe.cachedDataRejected) {
    throw new Error(`V8 rejected generated cached bytecode for ${label}`);
  }

  const deflated = zlib.deflateRawSync(jsc, { level: 9 });
  const iv = crypto.randomBytes(12);
  const cipher = crypto.createCipheriv('aes-256-gcm', key, iv);
  const ciphertext = Buffer.concat([cipher.update(deflated), cipher.final()]);
  const authTag = cipher.getAuthTag();

  // Wire format: [4B magic "NDB1"][4B wrappedLength BE][12B iv][16B authTag][ciphertext]
  const hdr = Buffer.alloc(8);
  hdr.write('NDB1', 0, 4, 'ascii');
  hdr.writeUInt32BE(wrapped.length, 4);
  const sealed = Buffer.concat([hdr, iv, authTag, ciphertext]);
  fs.writeFileSync(outputPath, sealed);

  // Guard against any accidental plaintext leakage inside the sealed asset
  const latin1 = sealed.toString('latin1');
  for (const forbidden of [
    'Unsupported endpoint',
    'NIDO_ACCOUNT_ACCESS_TOKEN',
    'buildSanitizedAccountPayload',
    'executeNidoAccountUpstreamCall',
    'Bạn là NidoAgent',
  ]) {
    if (latin1.includes(forbidden)) {
      throw new Error(`Plaintext leak detected inside sealed ${label} asset: ${forbidden}`);
    }
  }

  console.log(
    `    Sealed ${label}: js=${rawJs.length}B -> v8_jsc=${jsc.length}B -> sealed_bin=${sealed.length}B`
  );
}

const gwBin = path.join(outDir, 'gw.bin');
const agBin = path.join(outDir, 'ag.bin');
sealBundle('gateway', gatewayIn, gwBin);
sealBundle('agent', agentIn, agBin);

const loaderSource = `'use strict';
const crypto = require('node:crypto');
const path = require('node:path');
const sea = require('node:sea');
const v8 = require('node:v8');
const vm = require('node:vm');
const zlib = require('node:zlib');

v8.setFlagsFromString('--no-lazy');
v8.setFlagsFromString('--no-flush-bytecode');

const _a = [${Array.from(maskA).join(',')}];
const _b = [${Array.from(maskB).join(',')}];

function _k() {
  const out = Buffer.alloc(32);
  for (let i = 0; i < 32; i += 1) out[i] = _a[i] ^ _b[i];
  return out;
}

function _execAsset(assetName, virtualName) {
  const raw = Buffer.from(sea.getRawAsset(assetName));
  if (raw.length < 36 || raw.toString('ascii', 0, 4) !== 'NDB1') {
    throw new Error('Corrupted NidoOS sealed runtime asset');
  }
  const srcLen = raw.readUInt32BE(4);
  const iv = raw.subarray(8, 20);
  const tag = raw.subarray(20, 36);
  const enc = raw.subarray(36);
  const dec = crypto.createDecipheriv('aes-256-gcm', _k(), iv);
  dec.setAuthTag(tag);
  const jsc = zlib.inflateRawSync(Buffer.concat([dec.update(enc), dec.final()]));
  const sc = new vm.Script(' '.repeat(srcLen), { cachedData: jsc, filename: virtualName });
  if (sc.cachedDataRejected) {
    throw new Error('NidoOS sealed V8 bytecode mismatch');
  }
  const fn = sc.runInThisContext();
  const mod = { exports: {} };
  fn(mod.exports, require, mod, process.execPath, path.dirname(process.execPath));
}

const argv0Base = path.basename(process.argv[0] || '');
if (process.argv[2] === '--nido-sea-mode=agent') {
  process.argv.splice(2, 1);
  _execAsset('ag.bin', 'nido://agent');
} else if (argv0Base === 'nidoagent' || argv0Base === 'nidoagent-cli' || argv0Base.startsWith('nidoagent-sea')) {
  _execAsset('ag.bin', 'nido://agent');
} else {
  _execAsset('gw.bin', 'nido://gateway');
}
`;

fs.writeFileSync(path.join(outDir, 'sea-loader.cjs'), loaderSource, 'utf8');
