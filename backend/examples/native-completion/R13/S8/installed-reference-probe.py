import json
from pathlib import Path
import numpy as np
from scipy.sparse import diags
import fea_backend
from fea_backend.postprocessing.modal_sparse_reference import sparse_modal_reference
from fea_backend.native_policy import imported_vendor_modules
from fea_backend.solvers.native.advanced3d.common import source_hash
assert "site-packages" in Path(fea_backend.__file__).parts
n=64;k=200e9*.01*n/3;d=np.full(n,2*k);d[-1]=k
K=diags([-k*np.ones(n-1),d,-k*np.ones(n-1)],[-1,0,1]);M=diags(np.full(n,1000.))
b=np.zeros((n,3));b[:,0]=1000
values=4*k/1000*np.sin((2*np.arange(1,4)-1)*np.pi/(4*n+2))**2
result=sparse_modal_reference(K,M,b,values)
assert result.finite_modes==n and np.allclose(result.accessible_mass,[64000,0,0],rtol=1e-10)
assert [r[2:] for r in result.brackets]==[(0,1),(1,2),(2,3)]
assert not imported_vendor_modules()
Path(__file__).with_name("installed-reference.json").write_text(json.dumps(dict(status="passed",package=fea_backend.__file__,runtime_source_hash=source_hash(),finite_modes=result.finite_modes,accessible_mass=result.accessible_mass.tolist(),factorizations=result.factorizations,matrix_nnz=result.matrix_nnz,max_factor_nnz=result.max_factor_nnz,vendor_modules_imported=imported_vendor_modules()),indent=2),encoding="utf-8")
