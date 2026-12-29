import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const dir=path.dirname(fileURLToPath(import.meta.url));
const target=Number(process.argv[2]);
if(!Number.isSafeInteger(target)||target<=0||target===8895800324)throw Error('Specify the numeric ID of a separate test bot. Never supply a token.');
const out=path.resolve(dir,'../restore-stage');
if(fs.existsSync(out))throw Error('Stage directory already exists. Refusing to overwrite it or change its bot.');
for(const sub of ['dist','tgcloud/lib','tgcloud/endpoints'])fs.mkdirSync(path.join(out,sub),{recursive:true});
for(const [src,dst] of [
 ['../tgcloud/schema.js','tgcloud/schema.js'],['importer.js','tgcloud/lib/importer.js'],
 ['layout.js','tgcloud/lib/layout.js'],['endpoint.js','tgcloud/endpoints/restore.js'],
 ['index.html','dist/index.html'],['client.js','dist/client.js']
])fs.copyFileSync(path.join(dir,src),path.join(out,dst));
fs.writeFileSync(path.join(out,'tgcloud/lib/target.js'),'export const target='+target+';\n');
fs.writeFileSync(path.join(out,'tgcloud.jsonc'),JSON.stringify({static:{source:'dist'}}));
console.log('Built isolated importer. No data copied. Nothing deployed.');
