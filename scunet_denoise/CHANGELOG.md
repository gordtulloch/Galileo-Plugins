# Changelog — scunet_denoise Galileo plugin

All notable changes to this plugin are documented here ([Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format).

## [Unreleased]

### Added

- **First version.** Denoises the Library's thumbnails in the background with the SCUNet `color_real_psnr` network. ONNX Runtime and the model are downloaded from Options > SCUNet Denoise (no pip, so it works in the installed app); the model can also be chosen from a file. Listed in the marketplace; needs a Galileo newer than 0.9.14alpha, and says so on an older one.
