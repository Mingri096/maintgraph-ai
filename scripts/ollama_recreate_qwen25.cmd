@echo off
cd /d C:\\Users\\mingr\\.ollama\\gguf2
"C:\Users\mingr\AppData\Local\Programs\Ollama\ollama.exe" create qwen2.5:7b-instruct -f Modelfile > "C:\Users\mingr\Documents\deepseek-harness\default-workspace\jvzhilian\maintgraph-ai\logs\ollama_recreate.log" 2>&1
echo RECREATE_DONE >> "C:\Users\mingr\Documents\deepseek-harness\default-workspace\jvzhilian\maintgraph-ai\logs\ollama_recreate.log"
