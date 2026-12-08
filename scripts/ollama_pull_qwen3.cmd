@echo off
set OLLAMA_HOST=127.0.0.1:11434
set OLLAMA_KEEP_ALIVE=30m
"C:\Users\mingr\AppData\Local\Programs\Ollama\ollama.exe" pull qwen3:8b >>"%USERPROFILE%\.ollama\pull_qwen3.log" 2>&1
echo ALLDONE >>"%USERPROFILE%\.ollama\pull_qwen3.log"
