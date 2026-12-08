@echo off
cd /d C:\\Users\\mingr\\Documents\\deepseek-harness\\default-workspace\\jvzhilian\\maintgraph-ai
curl.exe -L --retry 5 -C - -o "C:\Users\mingr\.ollama\gguf2\qwen3\Qwen3-8B-Q4_K_M.gguf" "https://modelscope.cn/api/v1/models/unsloth/Qwen3-8B-GGUF/repo?Revision=master&FilePath=Qwen3-8B-Q4_K_M.gguf" > logs\qwen3_fetch.log 2>&1
echo FETCH_ALLDONE >> logs\qwen3_fetch.log
