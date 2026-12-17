// Usage: MODE=13 (production-like) or MODE=6 (lab's fixed setup)
const mode = (process.env.MODE || "13").trim();
const compound = [
  { vehicleId: 1, timestamp: 1 },
  { writerId: 1, sequence: 1 },
  { timestamp: 1, speed: 1 },
  { latitude: 1, longitude: 1 },
  { vehicleId: 1, temperature: 1 },
];
const single = ["vehicleId", "timestamp", "latitude", "longitude", "sequence", "speed", "temperature"];

for (const d of ["current", "retainer"]) {
  const c = db.getSiblingDB(d).geobit;
  c.createIndexes(compound);
  for (const f of single) {
    const name = f + "_1";
    const has = c.getIndexes().some(i => i.name === name);
    if (mode === "13" && !has) c.createIndex({ [f]: 1 });
    if (mode === "6" && has) c.dropIndex(name);
  }
  print(d + ": " + c.getIndexes().length + " indexes -> " + c.getIndexes().map(i => i.name).join(", "));
}
