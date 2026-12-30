# SCUNet Denoise

Removes noise from the **Library's thumbnails** (session thumbnails and LRGB or SHO color images) with [SCUNet](https://github.com/cszn/SCUNet), a neural network. Your FITS files are never changed, and stars seen in the original stay. It needs a Galileo newer than 0.9.14alpha; on an older one this page says so and does nothing.

A thumbnail appears as usual and is replaced by the cleaner one when it is ready. While that happens the **status bar** shows which picture is being worked on, how far through the batch and through that picture it is, and a **Cancel** button. It takes from a few seconds to a few minutes per thumbnail, depending on its size and your computer; a Raspberry Pi is much slower than a desktop. It needs about **1 GB of free memory** while working. If you close Galileo first, the thumbnails not yet done stay as they were.

Only thumbnails made while Galileo is running are denoised. To clean an existing one, use **Regenerate Thumbnail** on its session. Thumbnails made by the calibration run you start from Library > Calibration are not denoised in the installed app.

## Denoise thumbnails

Switches denoising on or off. It does nothing until the downloads below are in place.

## Download

Fetches what is missing: **ONNX Runtime**, which runs the network, and the **SCUNet model** — about 90 MB together. Galileo tells you the size and asks first. The files are checked before use and kept in Galileo's data folder, so updating the plugin keeps them.

## Cancel download

Stops the download. A part that already arrived complete is kept.

## Choose model file…

Uses a model file you already have (`scunet_color_real_psnr_256.onnx`) instead of downloading it. Only the exact file this version of the plugin expects is accepted.

## Remove downloads

Deletes ONNX Runtime and the model. If the denoiser has been used since Galileo started, some files may be in use: restart and press it again.
