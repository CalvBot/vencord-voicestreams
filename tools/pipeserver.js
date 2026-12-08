// The plugin's side of the volume pipe, as in native.ts: says 0 on connect, 50 after 4 s, 200 after 8 s
const net = require("net"); const t0 = Date.now();
const server = net.createServer(s => { console.log(((Date.now() - t0) / 1000).toFixed(1), "player connected, told 0"); s.on("error", () => {}); s.write("0\n");
  setTimeout(() => { s.write("50\n"); console.log("told 50"); }, 4000); setTimeout(() => { s.write("200\n"); console.log("told 200"); }, 8000); });
server.listen(String.fromCharCode(92, 92) + "." + String.fromCharCode(92) + "pipe" + String.fromCharCode(92) + process.argv[2]); setTimeout(() => process.exit(0), 16000);
