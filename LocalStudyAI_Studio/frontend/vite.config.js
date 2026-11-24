import {defineConfig} from 'vite';

export default defineConfig({
  server:{proxy:{'/api':{target:'http://127.0.0.1:8501',changeOrigin:true,headers:{Origin:'http://127.0.0.1:8501'}}}},
  build:{
    reportCompressedSize:false,
    rolldownOptions:{onwarn(warning,defaultHandler){
      // This is a client-only SPA; Astryx's RSC directives are intentionally irrelevant here.
      if(warning.code==='MODULE_LEVEL_DIRECTIVE')return;
      defaultHandler(warning);
    }},
  },
});
