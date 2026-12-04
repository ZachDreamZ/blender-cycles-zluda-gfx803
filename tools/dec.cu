extern "C" __global__ void dec(const unsigned int *in, float *out, int n)
{
  int i = blockIdx.x * blockDim.x + threadIdx.x;
  if (i >= n) {
    return;
  }
  const unsigned int value = in[i];
  const unsigned int mu = (1u << 16) - 1u;
  const float inv_hmu = 2.0f / float(mu);

  float nx = float(value & mu) * inv_hmu - 1.0f;
  float ny = float((value >> 16) & mu) * inv_hmu - 1.0f;
  const float nz = 1.0f - fabsf(nx) - fabsf(ny);
  const float t = fmaxf(-nz, 0.0f);

  const float rawx = nx;
  const float rawy = ny;

#ifdef SAFE
  nx += (nx < 0.0f) ? t : -t;
  ny += (ny < 0.0f) ? t : -t;
#else
  nx += copysignf(t, -nx);
  ny += copysignf(t, -ny);
#endif

  const float len = sqrtf(nx * nx + ny * ny + nz * nz);

  float *o = out + 8 * i;
  o[0] = rawx;
  o[1] = rawy;
  o[2] = nz;
  o[3] = t;
  o[4] = nx;
  o[5] = ny;
  o[6] = nz;
  o[7] = len;
}
