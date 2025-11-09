"""保险协调模块 - 纯业务数据结构

握手协调由编排层负责（HandshakeCoordinator）
失败通知由编排层和服务层协作处理
"""

from .service_coordinator import ServiceCoordinationInfo
from .failure_handler import FailureNotificationHandler, ServiceFailureNotification

__all__ = [
    "ServiceCoordinationInfo",
    "FailureNotificationHandler",
    "ServiceFailureNotification",
]
