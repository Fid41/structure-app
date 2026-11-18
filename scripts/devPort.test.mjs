// node --test scripts/devPort.test.mjs (part of `npm run test`).
import assert from "node:assert/strict";
import net from "node:net";
import { test } from "node:test";
import { pidFromNetstat, portBusyMessage, portInUse } from "./devPort.mjs";

const NETSTAT = `
Active Connections

  Proto  Local Address          Foreign Address        State           PID
  TCP    0.0.0.0:135            0.0.0.0:0              LISTENING       1056
  TCP    127.0.0.1:51730        127.0.0.1:5173         ESTABLISHED     9256
  TCP    127.0.0.1:15173        0.0.0.0:0              LISTENING       4444
  TCP    [::1]:5173             [::]:0                 LISTENING       13648
`;

test("pidFromNetstat finds the listener on the port, not a client or a longer port", () => {
  assert.equal(pidFromNetstat(NETSTAT, 5173), 13648);
  assert.equal(pidFromNetstat(NETSTAT, 135), 1056);
  assert.equal(pidFromNetstat(NETSTAT, 8080), null);
  assert.equal(pidFromNetstat("", 5173), null);
});

test("portBusyMessage names the process and the command that stops it", () => {
  assert.equal(
    portBusyMessage(5173, 13648, "win32"),
    "Port 5173 in use (PID 13648): another dev server is running; close it or run: taskkill /PID 13648 /T /F",
  );
  assert.equal(
    portBusyMessage(5173, 4321, "linux"),
    "Port 5173 in use (PID 4321): another dev server is running; close it or run: kill 4321",
  );
  assert.match(
    portBusyMessage(5173, null, "win32"),
    /^Port 5173 in use: another dev server is running; close it or run: Get-NetTCPConnection -LocalPort 5173/,
  );
  assert.match(portBusyMessage(5173, null, "darwin"), /run: kill \$\(lsof -ti tcp:5173/);
});

test("portInUse sees a listening server and a free port", async () => {
  const server = net.createServer();
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();
  assert.equal(await portInUse(port), true);
  await new Promise((resolve) => server.close(resolve));
  assert.equal(await portInUse(port), false);
});
