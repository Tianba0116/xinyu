"""请先按自己的推理工程修改下面的导入和字段，再另存为 model_adapter.py。"""

from my_inference import load_model, predict_video

MODEL_NAME = "我的多模态情绪识别模型"
model = load_model()  # 在服务启动时加载一次权重


def predict(path: str) -> dict:
    """path 是本次上传视频的临时绝对路径。请在返回前完成处理并关闭文件。"""
    result = predict_video(model, path)
    output = {"label": str(result["label"])}
    if "probabilities" in result:
        output["probabilities"] = {
            str(label): float(score)
            for label, score in result["probabilities"].items()
        }
    if "transcript" in result:
        output["transcript"] = result["transcript"]
    if "modalities" in result:
        output["modalities"] = list(result["modalities"])
    return output


# 可选。接入本地对话模型时，取消下面的注释并替换成自己的生成函数。
# from my_chat import generate_reply
#
# def reply(messages: list, emotion: dict | None) -> str:
#     return generate_reply(messages, emotion)
