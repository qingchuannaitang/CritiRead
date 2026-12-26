"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Loader2,
  RefreshCw,
  Server,
  Terminal,
} from "lucide-react";

import { getApiBaseUrl, resolveApiBaseUrl } from "@/lib/api";

type ConnectionState = "checking" | "connected" | "disconnected";

interface HealthPayload {
  status: string;
  service: string;
}

export function BackendHealthCard() {
  const [state, setState] = useState<ConnectionState>("checking");
  const [payload, setPayload] = useState<HealthPayload | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [latencyMs, setLatencyMs] = useState<number | null>(null);
  const [checkedAt, setCheckedAt] = useState<string | null>(null);

  const checkHealth = useCallback(async () => {
    setState("checking");
    setErrorMessage(null);

    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), 5000);
    const startedAt = performance.now();

    try {
      const baseUrl = await resolveApiBaseUrl();
      const response = await fetch(`${baseUrl}/api/health`, {
        method: "GET",
        cache: "no-store",
        signal: controller.signal,
      });

      const elapsed = Math.max(1, Math.round(performance.now() - startedAt));
      setLatencyMs(elapsed);
      setCheckedAt(
        new Date().toLocaleTimeString("zh-CN", {
          hour12: false,
        })
      );

      if (!response.ok) {
        throw new Error(`HTTP ${response.status} ${response.statusText}`.trim());
      }

      const data = (await response.json()) as Partial<HealthPayload>;
      if (data.status !== "ok" || !data.service) {
        throw new Error(`健康检查响应格式异常：${JSON.stringify(data)}`);
      }

      setPayload({ status: data.status, service: data.service });
      setState("connected");
    } catch (error) {
      setPayload(null);
      setLatencyMs(null);
      setCheckedAt(
        new Date().toLocaleTimeString("zh-CN", {
          hour12: false,
        })
      );

      if (error instanceof DOMException && error.name === "AbortError") {
        setErrorMessage("请求超时（5s）：未收到本地后端响应。");
      } else if (error instanceof Error) {
        setErrorMessage(error.message || "无法连接到本地后端服务。");
      } else {
        setErrorMessage("请求后端健康检查接口时发生未知错误。");
      }
      setState("disconnected");
    } finally {
      window.clearTimeout(timeoutId);
    }
  }, []);

  useEffect(() => {
    void checkHealth();
  }, [checkHealth]);

  return (
    <section
      aria-label="后端连接状态"
      className="rounded-xl border border-zinc-200 bg-white p-6 shadow-[0_1px_2px_rgba(0,0,0,0.02)]"
    >
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-zinc-100 pb-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-zinc-200 bg-zinc-50 text-zinc-700">
            <Server className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-zinc-900">
              本地后端联通性检测
            </h2>
            <p className="font-mono text-xs text-zinc-500">{`${getApiBaseUrl()}/api/health`}</p>
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          {state === "checking" && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-zinc-200 bg-zinc-100 px-3 py-1 text-xs font-medium text-zinc-700">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              检测中
            </span>
          )}
          {state === "connected" && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-800">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
              后端已连通
            </span>
          )}
          {state === "disconnected" && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-rose-200 bg-rose-50 px-3 py-1 text-xs font-medium text-rose-800">
              <AlertCircle className="h-3.5 w-3.5 text-rose-600" />
              后端未连通
            </span>
          )}

          <button
            type="button"
            onClick={() => void checkHealth()}
            disabled={state === "checking"}
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-200 bg-white px-3 py-1.5 text-xs font-medium text-zinc-700 transition-colors hover:bg-zinc-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${state === "checking" ? "animate-spin" : ""}`}
            />
            重新检测
          </button>
        </div>
      </div>

      <div className="mt-4">
        {state === "checking" && (
          <div className="rounded-lg border border-zinc-200/80 bg-zinc-50/70 px-4 py-3 text-sm text-zinc-600">
            正在请求本地 FastAPI 健康检查接口，验证服务状态与 CORS 配置...
          </div>
        )}

        {state === "connected" && payload && (
          <div className="space-y-3">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="rounded-lg border border-zinc-200/80 bg-zinc-50/60 px-3.5 py-2.5">
                <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                  Service
                </div>
                <div className="mt-0.5 font-mono text-sm font-medium text-zinc-900">
                  {payload.service}
                </div>
              </div>
              <div className="rounded-lg border border-zinc-200/80 bg-zinc-50/60 px-3.5 py-2.5">
                <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                  Status
                </div>
                <div className="mt-0.5 font-mono text-sm font-medium text-emerald-700">
                  {payload.status}
                </div>
              </div>
              <div className="rounded-lg border border-zinc-200/80 bg-zinc-50/60 px-3.5 py-2.5">
                <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                  Latency / Time
                </div>
                <div className="mt-0.5 font-mono text-sm text-zinc-800">
                  {latencyMs !== null ? `${latencyMs} ms` : "—"}
                  {checkedAt ? ` · ${checkedAt}` : ""}
                </div>
              </div>
            </div>

            <div className="rounded-lg border border-zinc-200/80 bg-zinc-50 px-3.5 py-2.5">
              <div className="text-[11px] font-medium text-zinc-500">
                原始响应 JSON
              </div>
              <pre className="mt-1 overflow-x-auto font-mono text-xs text-zinc-800">
                {JSON.stringify(payload, null, 2)}
              </pre>
            </div>
          </div>
        )}

        {state === "disconnected" && (
          <div className="space-y-3 rounded-lg border border-rose-200 bg-rose-50/60 p-4">
            <div className="flex items-start gap-2.5">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              <div className="space-y-1 text-sm">
                <p className="font-medium text-rose-900">
                  无法连接到本地后端服务（{`${getApiBaseUrl()}/api/health`}）
                </p>
                <p className="font-mono text-xs text-rose-800">
                  报错信息：{errorMessage}
                  {checkedAt ? `（检测时间 ${checkedAt}）` : ""}
                </p>
              </div>
            </div>

            <div className="rounded-md border border-rose-200/80 bg-white px-3.5 py-2.5">
              <div className="flex items-center gap-1.5 text-xs font-medium text-zinc-700">
                <Terminal className="h-3.5 w-3.5 text-zinc-500" />
                请确认已在本地启动 FastAPI 后端：
              </div>
              <code className="mt-1.5 block overflow-x-auto font-mono text-xs text-zinc-800">
                cd backend &amp;&amp; ./.venv/bin/uvicorn app.main:app --reload
                --host 127.0.0.1 --port 8000
              </code>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
