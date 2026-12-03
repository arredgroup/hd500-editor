// Ayuda para emular_instalacion.py: escribe (JSON) los mensajes USB que mandaría el instalador del editor.
import { readFileSync, writeFileSync } from 'node:fs';
import { installMessages } from '../../core/firmware/instalar.mjs';
const list = installMessages(readFileSync(process.argv[2])).map(m => ({ w: m.words, kind: m.kind }));
writeFileSync(process.argv[3], JSON.stringify(list));
console.log(`${list.length} mensajes`);
