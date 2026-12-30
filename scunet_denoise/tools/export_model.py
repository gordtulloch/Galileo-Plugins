#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
"""Make the plugin's ONNX model from the SCUNet authors' weights. Developer tool, not part of the plugin.

Needs ``torch einops timm thop onnx``. Download into one folder ``models/network_scunet.py`` from
https://github.com/cszn/SCUNet and ``scunet_color_real_psnr.pth`` from the KAIR v1.0 release, then:

    python export_model.py <that folder> <output.onnx>

Update MODEL in scunet_denoise/downloads.py with the size and SHA-256 it prints.
"""
import hashlib
import sys
from pathlib import Path

import torch

source, output = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.append(str(source))
from network_scunet import SCUNet

net = SCUNet(in_nc=3, config=[4] * 7, dim=64)
net.load_state_dict(torch.load(source / "scunet_color_real_psnr.pth", map_location="cpu", weights_only=True))
net.eval()
torch.onnx.export(net, (torch.zeros(1, 3, 256, 256),), str(output), input_names=["x"], output_names=["y"],
                  opset_version=18, dynamo=False)
data = output.read_bytes()
print(len(data), hashlib.sha256(data).hexdigest())
