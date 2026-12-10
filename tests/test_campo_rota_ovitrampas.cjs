const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
let retorno;
const ctx = {self: {postMessage: valor => { retorno = valor; }}, Float64Array, Int32Array, Uint8Array, Math, Map, Number, Error};
vm.runInNewContext(fs.readFileSync('static/js/campo_rota_ovitrampas.js', 'utf8'), ctx);
function calcular(ruas, pontos) {
  ctx.self.onmessage({data: {ruas: {features: ruas.map(coordinates => ({geometry: {type: 'LineString', coordinates}}))}, pontos}});
  return retorno;
}
let r = calcular([[[-49.3,-25.3],[-49.29,-25.3]]], [[-49.299,-25.3],[-49.298,-25.3]]);
assert.equal(r.partes.length, 1);
assert.equal(r.partes[0].aproximado, false);
assert.ok(Math.abs(r.partes[0].a[0] + 49.299) < 1e-8);
assert.ok(Math.abs(r.partes[0].b[0] + 49.298) < 1e-8);
r = calcular([[[-49.3,-25.3],[-49.299,-25.3]], [[-49.2989,-25.3],[-49.298,-25.3]]], [[-49.3,-25.3],[-49.298,-25.3]]);
assert.ok(r.partes.some(t => t.aproximado));
assert.ok(r.partes.some(t => !t.aproximado));
r = calcular([[[-49.3,-25.3],[-49.299,-25.3]], [[-49.29,-25.3],[-49.289,-25.3]]], [[-49.3,-25.3],[-49.289,-25.3]]);
assert.equal(r.partes.length, 1);
assert.equal(r.partes[0].aproximado, true);
console.log('Rota segue segmentos, conecta pequenas quebras e sinaliza trechos desconectados.');
