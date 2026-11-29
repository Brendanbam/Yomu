# Adapted from https://github.com/zhuang2002/Cobra
# Copyright Junhao Zhuang, Lingen Li, Xuan Ju, Zhaoyang Zhang, Chun Yuan and Ying Shan, Apache-2.0
"""Colors manga pages after reference art with Cobra (SIGGRAPH 2025), in its "line + shadow" mode for screentoned
manga. setup.ps1 clones Cobra next to this file, whose fork of diffusers holds the model classes."""

import os
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from huggingface_hub import snapshot_download
from PIL import Image
from torchvision import transforms

COBRA_DIR = Path(__file__).resolve().parent / "Cobra"
sys.path.insert(0, str(COBRA_DIR))

from cobra_utils.utils import (  # noqa: E402
    MultiHiddenResNetModel,
    get_pixart_config,
    init_causal_dit,
    process_image,
    process_image_Q_varres,
    process_image_ref_varres,
    res_skip,
)
from diffusers import (  # noqa: E402
    CausalSparseDiTControlModel,
    CausalSparseDiTModel,
    CobraPixArtAlphaPipeline,
    PixArtTransformer2DModel,
)
from peft import LoraConfig  # noqa: E402
from transformers import CLIPImageProcessor, CLIPVisionModelWithProjection  # noqa: E402

PIXART = "PixArt-alpha/PixArt-XL-2-1024-MS"
STEPS = 10
# Reference patches per quarter of the page. Each adds about 600 tokens to every step; 16 in all fit a 12 GB GPU,
# where the demo's 80 spill into system memory and take minutes a page
TOP_K = 4
SEED = 0
STEP_PAUSE = 0.04
DTYPE = torch.float16

RESOLUTIONS = [[800, 800], [768, 896], [704, 928], [672, 960], [640, 1024], [608, 1056], [576, 1088], [576, 1184]]
RESOLUTIONS += [[896, 768], [928, 704], [960, 672], [1024, 640], [1056, 608], [1088, 576], [1184, 576]]

normalize = transforms.Compose([transforms.ToTensor(), transforms.Normalize([0.5] * 3, [0.5] * 3)])


def download_weights(local_only: bool = False) -> tuple[str, str]:
    """Only what the "line + shadow" mode uses, and PixArt without its 20 GB text encoder, which Cobra replaces
    with saved prompt embeddings."""
    cobra = snapshot_download(
        "JunhaoZhuang/Cobra",
        allow_patterns=["LE/*", "image_encoder/*", "shadow_GSRP/*", "shadow_ckpt/*"],
        local_files_only=local_only,
    )
    pixart = snapshot_download(
        PIXART,
        allow_patterns=["model_index.json", "scheduler/*", "transformer/*.json", "transformer/*.safetensors",
                        "vae/*.json", "vae/*.safetensors"],
        local_files_only=local_only,
    )
    return cobra, pixart


def pause_for_desktop(module, inputs, output):
    torch.cuda.synchronize()
    time.sleep(STEP_PAUSE)


def portrait_slices(image: Image.Image, ratio: float) -> list[Image.Image]:
    """[image] cut side by side into pieces about as wide as a page of [ratio], so a widescreen episode screenshot
    gives several references instead of being cropped to its middle third."""
    count = min(4, max(1, round(image.width / image.height / ratio)))
    width = image.width // count
    return [image.crop((i * width, 0, (i + 1) * width, image.height)) for i in range(count)]


def closest_resolution(image: Image.Image) -> tuple[int, int]:
    ratio = image.width / image.height
    width, height = min(RESOLUTIONS, key=lambda r: abs(ratio - r[0] / r[1]))
    return width, height


class CobraColorizer:
    def __init__(self):
        # setup.ps1 downloads the weights; checking for updates online would fail when the PC starts offline
        cobra, pixart = download_weights(local_only=True)

        self.line_model = res_skip()
        self.line_model.load_state_dict(torch.load(os.path.join(cobra, "LE", "erika.pth")))
        self.line_model.eval().cuda()

        self.image_processor = CLIPImageProcessor()
        self.image_encoder = CLIPVisionModelWithProjection.from_pretrained(
            os.path.join(cobra, "image_encoder"),
        ).to("cuda", dtype=DTYPE)

        self.gsrp = MultiHiddenResNetModel([128, 128, 256, 512, 512], 5)
        self.gsrp.load_state_dict(
            torch.load(os.path.join(cobra, "shadow_GSRP", "MultiResNetModel.bin"), map_location="cpu"),
            strict=True,
        )
        self.gsrp.to("cuda", dtype=DTYPE)

        config = get_pixart_config()
        keys = ["num_attention_heads", "attention_head_dim", "in_channels", "out_channels", "num_layers", "dropout",
                "norm_num_groups", "cross_attention_dim", "attention_bias", "sample_size", "patch_size",
                "activation_fn", "num_embeds_ada_norm", "upcast_attention", "norm_type", "norm_elementwise_affine",
                "norm_eps", "caption_channels", "attention_type"]
        dit_config = {key: config.get(key) for key in keys}

        transformer = PixArtTransformer2DModel.from_pretrained(pixart, subfolder="transformer")
        causal_dit = init_causal_dit(CausalSparseDiTModel(**dit_config), transformer)
        del transformer
        controlnet = CausalSparseDiTControlModel(cond_chanels=9, **dit_config)

        causal_dit.add_adapter(LoraConfig(
            r=128,
            lora_alpha=128,
            init_lora_weights="gaussian",
            target_modules=["to_k", "to_q", "to_v", "to_out.0", "proj_in", "proj_out", "ff.net.0.proj", "ff.net.2",
                            "proj", "linear", "linear_1", "linear_2"],
        ))
        causal_dit.load_state_dict(
            torch.load(os.path.join(cobra, "shadow_ckpt", "transformer_lora_pos.bin"), map_location="cpu"),
            strict=False,
        )
        controlnet.load_state_dict(
            torch.load(os.path.join(cobra, "shadow_ckpt", "controlnet.bin"), map_location="cpu"),
            strict=True,
        )
        causal_dit.to("cuda", dtype=DTYPE)
        controlnet.to("cuda", dtype=DTYPE)

        self.pipeline = CobraPixArtAlphaPipeline.from_pretrained(
            pixart,
            transformer=causal_dit,
            controlnet=controlnet,
            torch_dtype=DTYPE,
        ).to("cuda")
        # A breather after every step lets Windows draw the desktop, which otherwise stutters while a page colors
        self.pipeline.transformer.register_forward_hook(pause_for_desktop)

        # Reference patches and their CLIP embeddings, per series and page shape
        self.reference_cache: dict[tuple, tuple[list[Image.Image], torch.Tensor]] = {}

    def colorize(self, page: Image.Image, references_key, references: list[Path]) -> np.ndarray:
        """The page colored after [references], as RGB at 1.5 times Cobra's working resolution."""
        width, height = closest_resolution(page)
        gray = page.convert("L").convert("RGB").resize((width, height))
        sketch = self.extract_sketch(gray)

        reference_patches, reference_embeddings = self.references(references_key, references, width, height)
        with torch.no_grad():
            query_embeddings = self.embed(process_image_Q_varres(gray, width, height))
            similarity = F.cosine_similarity(
                query_embeddings.unsqueeze(1),
                reference_embeddings.unsqueeze(0),
                dim=-1,
            )
            top_k = min(TOP_K, len(reference_patches))
            best = torch.argsort(similarity, descending=True, dim=1)[:, :top_k].tolist()
            chosen = [
                [reference_patches[i].resize((width // 2, height // 2)).convert("RGB") for i in row]
                for row in best
            ]

        generator = torch.Generator(device="cuda").manual_seed(SEED)
        hint_mask = Image.new("RGB", (width // 8, height // 8), "black")
        low_res = self.pipeline(
            cond_input=sketch,
            cond_refs=chosen,
            hint_mask=hint_mask,
            hint_color=sketch,
            num_inference_steps=STEPS,
            generator=generator,
        )[0][0]

        # Cobra's super-resolution pass, which takes detail from the page and colors from the low-res result
        with torch.no_grad():
            detail = sketch.resize((int(width * 1.5), int(height * 1.5)))
            color = normalize(low_res.resize(detail.size)).unsqueeze(0).to("cuda", dtype=DTYPE)
            bw = normalize(detail).unsqueeze(0).to("cuda", dtype=DTYPE)
            h_color, hidden_color = self.pipeline.vae._encode(color, return_dict=False, hidden_flag=True)
            _, hidden_bw = self.pipeline.vae._encode(bw, return_dict=False, hidden_flag=True)
            hidden = self.gsrp([torch.cat((c, b), dim=1) for c, b in zip(hidden_color, hidden_bw)])
            output = self.pipeline.vae._decode(h_color.sample(), return_dict=False, hidden_list=hidden)[0]
            output = output.clamp(-1, 1)[0] * 0.5 + 0.5
            result = (output.permute(1, 2, 0).float().cpu().numpy() * 255).astype(np.uint8)
        torch.cuda.empty_cache()
        return result

    def references(self, key, paths: list[Path], width: int, height: int):
        cache_key = (key, width, height)
        if cache_key not in self.reference_cache:
            if len(self.reference_cache) > 8:
                self.reference_cache.clear()
            patches = []
            for path in paths:
                for piece in portrait_slices(Image.open(path).convert("RGB"), width / height):
                    patches += process_image_ref_varres(process_image(piece, width, height), width, height)
            self.reference_cache[cache_key] = (patches, self.embed(patches))
        return self.reference_cache[cache_key]

    def embed(self, images: list[Image.Image]) -> torch.Tensor:
        # In batches, as a series' art makes over a hundred patches, too many for the GPU at once
        embeddings = []
        with torch.no_grad():
            for start in range(0, len(images), 32):
                pixels = self.image_processor(images=images[start:start + 32], return_tensors="pt").pixel_values
                embeddings.append(self.image_encoder(pixels.to("cuda", dtype=self.image_encoder.dtype)).image_embeds)
        return torch.cat(embeddings)

    def extract_sketch(self, gray: Image.Image) -> Image.Image:
        """Line art from the page, with its solid blacks and mid-gray screentones kept as Cobra's shadow mode
        expects."""
        source = np.array(gray.convert("L"))
        rows = int(np.ceil(source.shape[0] / 16)) * 16
        cols = int(np.ceil(source.shape[1] / 16)) * 16
        patch = np.ones((1, 1, rows, cols), dtype="float32")
        patch[0, 0, :source.shape[0], :source.shape[1]] = source
        with torch.no_grad():
            lines = self.line_model(torch.from_numpy(patch).cuda()).cpu().numpy()[0, 0]
        lines = np.clip(lines, 0, 255)[:source.shape[0], :source.shape[1]].astype(np.uint8)
        sketch = np.array(Image.fromarray(lines).convert("RGB"))

        page = np.array(gray)
        black, black_value, gray_value, upper = 74, 18, 155, 145
        sketch[page <= black] = black_value
        sketch[(sketch > gray_value) & (page < upper) & (page > black)] = gray_value
        return Image.fromarray(sketch)
