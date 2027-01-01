# PrestoZL with cuFFT from CUDA 11.8. The original image has CUDA 11.7, whose cuFFT fails on newer
# GPUs such as the RTX 6000 Ada (cuFFT error 5: CUFFT_INTERNAL_ERROR).
#   docker build -t one_ring_prestozl v2/docker/prestozl
FROM nvidia/cuda:11.8.0-runtime-ubuntu20.04 AS cuda
FROM zjlabastro/prestozl:v1.0
COPY --from=cuda /usr/local/cuda/lib64/libcufft.so.10* /opt/cufft/
ENV LD_LIBRARY_PATH=/opt/cufft:/home/soft/presto/lib
