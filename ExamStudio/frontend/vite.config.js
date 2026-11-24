import {defineConfig} from 'vite';
export default defineConfig({server:{proxy:{'/api':'http://127.0.0.1:8520'}},build:{reportCompressedSize:false,rolldownOptions:{onwarn(w,d){if(w.code!=='MODULE_LEVEL_DIRECTIVE')d(w);}}}});
