"""Original supervised CDCP unimodal heads, evaluated without other modalities.

The underlying checkpoint must have been trained with the matching feature
extractor and speaker encoding. This module does not extract raw features.
"""

import torch
from torch.nn.utils.rnn import pad_sequence


# The three gate names follow model.py's original order of base, same-speaker,
# and cross-speaker context, even where their names look counterintuitive.
HEADS = {
    "text": (1024, "textf_input", "t_t", "t_k", "t_t_s", "t_t_c",
             "t_t_gate", "a_t_gate", "v_t_gate", "features_reduce_t", "t_output_layer"),
    "audio": (300, "acouf_input", "a_a", "a_k", "a_a_s", "a_a_c",
              "a_a_gate", "t_a_gate", "v_a_gate", "features_reduce_a", "a_output_layer"),
    "visual": (342, "visuf_input", "v_v", "v_k", "v_v_s", "v_v_c",
               "v_v_gate", "t_v_gate", "a_v_gate", "features_reduce_v", "v_output_layer"),
}


@torch.inference_mode()
def _head_forward_group(net, modality, group, device):
    """Return B x T x classes probabilities for a group of unpadded dialogues."""
    if modality not in HEADS:
        raise ValueError("Unsupported modality")
    width, *names = HEADS[modality]
    modules = [getattr(net, name) for name in names]
    projection, base_net, graph, same_net, cross_net, base_gate, same_gate, cross_gate, reduction, classifier = modules
    features = []
    speakers = []
    lengths = []
    for feature, speaker in group:
        feature = torch.as_tensor(feature, dtype=torch.float32, device=device)
        speaker = torch.as_tensor(speaker, dtype=torch.float32, device=device)
        if feature.ndim != 2 or feature.shape[1] != width or not 1 <= feature.shape[0] <= 64:
            raise ValueError(f"{modality} must be T x {width}, with T between 1 and 64")
        if speaker.shape != (len(feature), net.n_speakers):
            raise ValueError("Invalid speaker shape")
        if not torch.isfinite(feature).all() or not torch.isfinite(speaker).all():
            raise ValueError("Features must be finite")
        if not torch.all((speaker == 0) | (speaker == 1)) or not torch.all(speaker.sum(dim=1) == 1):
            raise ValueError("Each speaker row must be one-hot")
        features.append(feature)
        speakers.append(speaker)
        lengths.append(len(feature))
    if not features:
        raise ValueError("At least one dialogue is required")
    padded = pad_sequence(features)
    qmask = pad_sequence(speakers).permute(1, 0, 2)
    mask = pad_sequence([torch.ones(n, device=device) for n in lengths], batch_first=True)
    indices = qmask.argmax(-1)
    for i, length in enumerate(lengths):
        indices[i, length:] = net.speaker_embeddings.padding_idx
    speaker_embeddings = net.speaker_embeddings(indices)
    projected = projection(padded.permute(1, 2, 0)).transpose(1, 2)
    base = base_net(projected, projected, mask, speaker_embeddings)
    same_mask, cross_mask = graph(base, mask, qmask)
    same = same_net(projected, projected, same_mask, speaker_embeddings)
    cross = cross_net(projected, projected, cross_mask, speaker_embeddings)
    representation = reduction(torch.cat([base_gate(base), same_gate(same), cross_gate(cross)], dim=-1))
    return torch.softmax(classifier(representation), dim=-1)


def head_forward(net, modality, features, speakers, device):
    """Return T x classes probabilities for one unpadded dialogue."""
    return _head_forward_group(net, modality, [(features, speakers)], device)[0]
