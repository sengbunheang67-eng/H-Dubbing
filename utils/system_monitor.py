"""
Hardware and system monitoring (CPU, GPU, RAM) using psutil & GPUtil
"""
import psutil

try:
    import GPUtil
    GPU_AVAILABLE = True
except ImportError:
    GPU_AVAILABLE = False

class SystemMonitor:
    @staticmethod
    def get_cpu_usage() -> float:
        """Returns CPU usage percentage"""
        return psutil.cpu_percent(interval=None)

    @staticmethod
    def get_ram_usage() -> dict:
        """Returns RAM usage stats (percent, used_gb, total_gb)"""
        mem = psutil.virtual_memory()
        return {
            "percent": mem.percent,
            "used_gb": round(mem.used / (1024 ** 3), 2),
            "total_gb": round(mem.total / (1024 ** 3), 2)
        }

    @staticmethod
    def get_gpu_usage() -> list:
        """Returns list of GPUs and their load/memory if available"""
        if not GPU_AVAILABLE:
            return []
        try:
            gpus = GPUtil.getGPUs()
            return [
                {
                    "name": gpu.name,
                    "load": round(gpu.load * 100, 1),
                    "memory_used": gpu.memoryUsed,
                    "memory_total": gpu.memoryTotal,
                    "temperature": gpu.temperature
                }
                for gpu in gpus
            ]
        except Exception:
            return []
