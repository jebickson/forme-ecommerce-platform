import { generateKeyPairSync, randomBytes } from "node:crypto";
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";

const output = resolve(process.argv[2] ?? ".local-backups/security-tools/.env.local-security");
const services = ["USER", "PRODUCT", "ORDER", "PAYMENT", "DELIVERY", "NOTIFICATION", "SUPPORT"];
const secret = () => randomBytes(32).toString("hex");
const keys = generateKeyPairSync("rsa", {
  modulusLength: 3072,
  publicKeyEncoding: { type: "spki", format: "pem" },
  privateKeyEncoding: { type: "pkcs8", format: "pem" },
});

const values = {
  JWT_PUBLIC_KEY_B64: Buffer.from(keys.publicKey).toString("base64"),
  JWT_PRIVATE_KEY_B64: Buffer.from(keys.privateKey).toString("base64"),
};
for (const name of ["ADMIN_MFA_KEY", "BROKER_OPERATOR_PASSWORD", "ORDER_TO_PRODUCT_TOKEN", "PRODUCT_TO_ORDER_TOKEN",
  "ORDER_DELIVERY_TOKEN", "PAYMENT_SERVICE_TOKEN", "ORDER_REFUND_TOKEN", "INVOICE_SERVICE_TOKEN",
  "USER_SERVICE_TOKEN", "PASSWORD_RESET_MAIL_TOKEN", "REDIS_PASSWORD", ...services.flatMap((s) => [`DB_${s}_PASSWORD`, `BROKER_${s}_PASSWORD`])]) {
  values[name] = secret();
}
await mkdir(dirname(output), { recursive: true });
try {
  await writeFile(output, Object.entries(values).map(([key, value]) => `HARDENED_${key}=${value}`).join("\n") + "\n", { flag: "wx", mode: 0o600 });
  console.log("Created a local security credentials file outside Git tracking.");
} catch (error) {
  if (error.code !== "EEXIST") throw error;
  console.log("Retaining the current local security credentials.");
}
