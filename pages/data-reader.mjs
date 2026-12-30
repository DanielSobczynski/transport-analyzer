export function decode(catalog, buffer) {
  const size = catalog.cells + catalog.poi;
  if (catalog.schema !== 1 || catalog.missing !== 65535 ||
      catalog.format !== 'uint16le-interleaved-walk-transit-seconds' ||
      buffer.byteLength !== size * 4) throw Error('Unsupported or truncated time file');
  const view = new DataView(buffer);
  const walk = new Uint16Array(size), transit = new Uint16Array(size), best = new Uint16Array(size);
  for (let i = 0; i < size; i++) {
    walk[i] = view.getUint16(4*i, true);
    transit[i] = view.getUint16(4*i+2, true);
    best[i] = Math.min(walk[i], transit[i]);
  }
  return {walk_only: walk, via_transit: transit, combined: best};
}

export function verify(catalog, layers, scenario, times) {
  if (scenario.metrics.length !== 12 || times.combined[scenario.origin_idx] !== 0)
    throw Error('Invalid origin or metrics');
  let id = 0;
  for (const key of ['cells','poi']) {
    if (layers[key].features.length !== catalog[key]) throw Error('Layer size mismatch');
    for (const f of layers[key].features) if (f.id !== id++) throw Error('Point mapping mismatch');
  }
  for (const row of scenario.metrics) {
    const actual = {cells:0,residents:0,city_residents:0,poi:0,city_poi:0};
    for (const f of layers.cells.features) {
      if (times[row.mode][f.id] > 60*row.minutes) continue;
      actual.cells++;
      actual.residents += f.properties.population;
      if (f.properties.in_city) actual.city_residents += f.properties.population;
    }
    for (const f of layers.poi.features) {
      if (times[row.mode][f.id] > 60*row.minutes) continue;
      actual.poi++;
      if (f.properties.in_city) actual.city_poi++;
    }
    for (const key in actual) if (row[key] !== actual[key])
      throw Error('Metric mismatch: '+row.mode+' / '+row.minutes+' / '+key);
  }
}

export async function fetchAsset(asset) {
  const response = await fetch('./data/'+asset.file);
  if (!response.ok) throw Error('Missing '+asset.file);
  let bytes = await response.arrayBuffer();
  if (asset.encoding === 'gzip') {
    if (bytes.byteLength !== asset.packed_bytes) throw Error('Compressed size mismatch');
    if (!globalThis.DecompressionStream) throw Error('Use a browser with gzip stream support');
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
    bytes = await new Response(stream).arrayBuffer();
  }
  if (bytes.byteLength !== asset.bytes) throw Error('File size mismatch');
  if (globalThis.crypto?.subtle) {
    const digest = new Uint8Array(await crypto.subtle.digest('SHA-256',bytes));
    const hash = Array.from(digest, b=>b.toString(16).padStart(2,'0')).join('');
    if (hash !== asset.sha256) throw Error('Checksum mismatch');
  }
  return bytes;
}
