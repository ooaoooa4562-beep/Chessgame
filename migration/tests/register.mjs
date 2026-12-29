import {registerHooks} from 'node:module';
registerHooks({resolve(specifier,context,nextResolve){
 if(specifier==='sdk'||specifier==='sdk/db')return {url:new URL('./sdk.mjs',import.meta.url).href,shortCircuit:true};
 return nextResolve(specifier,context);
}});
