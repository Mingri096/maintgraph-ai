@echo off
cd /d C:\\Users\\mingr\\.ollama\\gguf2\\qwen3
"C:\Users\mingr\AppData\Local\Programs\Ollama\ollama.exe" create qwen3:8b -f Modelfile > "C:\Users\mingr\Documents\deepseek-harness\default-workspace\jvzhilian\maintgraph-ai\logs\qwen3_create.log" 2>&1
echo CREATE_DONE >> "C:\Users\mingr\Documents\deepseek-harness\default-workspace\jvzhilian\maintgraph-ai\logs\qwen3_create.log"
